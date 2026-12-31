//! Single-module compiler and disposable local builds. No access to CI keys.
use crate::{
    DEFAULT_SERVICES, EFFECTS, LYRICS, MAX_RAW, app, package, page_only, read, stage, supported,
};
use anyhow::{Context, Result, ensure};
use nsh_package::{App, SecretKey};
use oxc::{allocator::Allocator, parser::Parser, span::SourceType};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, io::Write as _, path::Path};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct EffectsManifest<'a> {
    id: &'a str,
    version: &'a str,
    revision: u64,
    data_tag: &'a str,
    data_sha256: &'a str,
}

// Data releases use the catalog's canonical u32 components, independently of
// the narrower page version range needed for the monotonic NSH build number.
fn valid_data_tag(tag: &str) -> bool {
    let Some(version) = tag
        .strip_prefix("effects-v")
        .or_else(|| tag.strip_prefix("effects-data-v"))
    else {
        return false;
    };
    let mut parts = version.split('.');
    (0..3).all(|_| {
        parts
            .next()
            .is_some_and(|part| part.parse::<u32>().is_ok_and(|n| n.to_string() == part))
    }) && parts.next().is_none()
}

fn effects_page(native: &Path) -> Result<App> {
    let raw = read(&native.join("manifest.json"), 32768)?;
    // Serde also accepts positional structs. Require a named object and avoid
    // echoing private field names or values in deserialization diagnostics.
    ensure!(
        raw.trim_ascii_start().starts_with(b"{"),
        "expected effects object"
    );
    let manifest: EffectsManifest<'_> = serde_json::from_slice(&raw)
        .ok()
        .context("cannot decode effects manifest")?;
    ensure!(
        manifest.id == "tech.yunn.effects"
            && (3..=9_007_199_254_740_991).contains(&manifest.revision)
            && valid_data_tag(manifest.data_tag)
            && manifest.data_sha256.len() == 64
            && manifest
                .data_sha256
                .bytes()
                .all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f')),
        "unexpected effects manifest"
    );
    app(EFFECTS, manifest.version)
}

// No worker or additional capabilities. Decode the original bytes (not a
// reserialized Value) so duplicate fields at either level are also rejected.
fn page_only_app(raw: &[u8], slug: &str, name: &str) -> Result<App> {
    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Capability {
        version: u8,
    }

    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Manifest {
        id: String,
        name: String,
        version: String,
        protocol: u8,
        request: Vec<String>,
        settings: Vec<()>,
        // The caller checks the slug-specific field. Aliasing the two names
        // here makes Serde reject a manifest declaring both as a duplicate.
        #[serde(rename = "lyricStyles", alias = "playerThemes")]
        capability: Capability,
    }

    let manifest: Manifest = serde_json::from_slice(raw)
        .ok()
        .context("cannot decode page-only manifest")?;
    ensure!(
        manifest.id == format!("tech.yunn.{slug}")
            && manifest.name == name
            && manifest.protocol == 2
            && manifest.request == ["ui"]
            && manifest.settings.is_empty()
            && manifest.capability.version == 1,
        "expected a page-only {slug} v1 service"
    );
    app(slug, &manifest.version)
}

fn service_page(service: &Path, slug: &str) -> Result<App> {
    let raw = read(&service.join("manifest.json"), 32768)?;
    let manifest: Value = serde_json::from_slice(&raw)?;
    if let Some((capability, name)) = page_only(slug) {
        // Serde structs also accept positional arrays. Require named objects.
        ensure!(
            manifest[capability].is_object(),
            "expected {capability} object"
        );
        return page_only_app(&raw, slug, name);
    }
    ensure!(
        manifest["id"] == format!("tech.yunn.{slug}")
            && manifest["protocol"] == 2
            && manifest.get("lyricStyles").is_none()
            && manifest.get("playerThemes").is_none()
            && manifest.get("native").is_none(),
        "unexpected service manifest"
    );
    if slug == LYRICS {
        // `lyricSearch` is a worker capability, not an NSH permission. The
        // service release policy separately pins the exact sources and hosts.
        let search = &manifest["lyricSearch"];
        ensure!(
            search["version"] == 1
                && search["sources"].as_array().is_some_and(|sources| {
                    (1..=16).contains(&sources.len()) && sources.iter().all(Value::is_object)
                })
                && manifest["request"] == json!(["ui"])
                && manifest["settings"] == json!([])
                && ["browse", "editor", "autoHosts"]
                    .iter()
                    .all(|k| manifest.get(k).is_none()),
            "expected a lyrics-only lyricSearch v1 service"
        );
    } else {
        ensure!(
            manifest["browse"].is_object() && manifest.get("lyricSearch").is_none(),
            "expected a playback service"
        );
    }
    app(
        slug,
        manifest["version"].as_str().context("missing version")?,
    )
}

fn module(base: &Path, slug: &str) -> Result<(App, String)> {
    ensure!(supported(slug), "unsupported page");
    let source = base.join(if slug == EFFECTS { "presets" } else { slug });
    let native = source.join("native");
    for dir in [base, &source, &native] {
        ensure!(
            dir.symlink_metadata()?.is_dir(),
            "expected a real directory"
        );
    }
    let page = if slug == EFFECTS {
        effects_page(&native)?
    } else {
        service_page(&source, slug)?
    };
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

pub(super) fn compile(base: &Path, slug: &str, version: &str, file: &Path) -> Result<()> {
    let (page, js) = module(base, slug)?;
    ensure!(page.version == version, "tag and manifest version differ");
    fs::File::create_new(file)?.write_all(js.as_bytes())?;
    Ok(())
}

pub(super) fn dev(base: &Path, out: &Path, slug: Option<&str>) -> Result<()> {
    let root = SecretKey::generate()?;
    stage(out, |dir| {
        fs::write(
            dir.join("pages.pub"),
            format!("{}\n", root.public().to_base64()),
        )?;
        let names = slug
            .as_ref()
            .map_or(DEFAULT_SERVICES.as_slice(), std::slice::from_ref);
        for &name in names {
            let (page, js) = module(base, name).with_context(|| format!("{name} native page"))?;
            package(dir, &page, &js, &root)?;
        }
        Ok(())
    })
}
