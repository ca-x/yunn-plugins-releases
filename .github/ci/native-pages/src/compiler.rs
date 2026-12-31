//! Single-module compiler and disposable local builds. No access to CI keys.
use crate::{MAX_RAW, SERVICES, app, package, read, stage};
use anyhow::{Context, Result, ensure};
use nsh_package::{App, SecretKey};
use oxc::{allocator::Allocator, parser::Parser, span::SourceType};
use serde_json::Value;
use std::{fs, io::Write as _, path::Path};

fn module(services: &Path, slug: &str) -> Result<(App, String)> {
    ensure!(SERVICES.contains(&slug), "unsupported service");
    let service = services.join(slug);
    let native = service.join("native");
    for dir in [services, &service, &native] {
        ensure!(
            dir.symlink_metadata()?.is_dir(),
            "expected a real directory"
        );
    }
    let manifest: Value = serde_json::from_slice(&read(&service.join("manifest.json"), 32768)?)?;
    ensure!(
        manifest["id"] == format!("tech.yunn.{slug}")
            && manifest["protocol"] == 2
            && manifest["browse"].is_object()
            && manifest.get("native").is_none(),
        "unexpected service manifest"
    );
    let page = app(
        slug,
        manifest["version"].as_str().context("missing version")?,
    )?;
    let tsx = String::from_utf8(read(&native.join("Page.tsx"), MAX_RAW)?)?;
    // Diagnostics include the private source. Do not forward them to a public log.
    let js = nsh_bundler::compile_module("Page.tsx", &tsx, &[])
        .ok()
        .context("cannot compile Page.tsx")?;
    ensure!(js.len() as u64 <= MAX_RAW, "oversized module");
    // compile_module leaves imports intact. Do not resolve files or run JS.
    let arena = Allocator::default();
    let parsed = Parser::new(&arena, &js, SourceType::mjs()).parse();
    let record = parsed.module_record;
    ensure!(
        parsed.diagnostics.is_empty()
            && record.dynamic_imports.is_empty()
            && record
                .local_export_entries
                .iter()
                .any(|entry| entry.export_name.is_default())
            && record.requested_modules.keys().all(|module| matches!(
                module.as_str(),
                "nsh:rt" | "nsh" | "nsh/base" | "nsh/i18n" | "nsh-ui" | "yunn"
            )),
        "expected a self-contained extension with a default export and host imports only"
    );
    Ok((page, js))
}

pub(super) fn compile(services: &Path, slug: &str, version: &str, file: &Path) -> Result<()> {
    let (page, js) = module(services, slug)?;
    ensure!(page.version == version, "tag and manifest version differ");
    fs::File::create_new(file)?.write_all(js.as_bytes())?;
    Ok(())
}

pub(super) fn dev(services: &Path, out: &Path, slug: Option<&str>) -> Result<()> {
    let root = SecretKey::generate()?;
    stage(out, |dir| {
        fs::write(
            dir.join("pages.pub"),
            format!("{}\n", root.public().to_base64()),
        )?;
        let names = slug
            .as_ref()
            .map_or(SERVICES.as_slice(), std::slice::from_ref);
        for &name in names {
            let (page, js) =
                module(services, name).with_context(|| format!("{name} native page"))?;
            package(dir, &page, &js, &root)?;
        }
        Ok(())
    })
}
