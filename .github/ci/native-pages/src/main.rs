//! Build single-module NSH extensions. No JS engine, plugin scripts or key files.
use anyhow::{Context, Result, bail, ensure};
use base64::{Engine as _, engine::general_purpose::STANDARD};
use nsh_package::{
    ApiVersion, App, Contents, Extension, PublicKey, Requirements, SecretKey, TrustStore,
};
use serde_json::json;
use std::{
    env, fs,
    io::Read as _,
    path::Path,
    time::{SystemTime, UNIX_EPOCH},
};

#[cfg(feature = "compiler")]
mod compiler;
#[cfg(not(feature = "compiler"))]
mod signing;
#[cfg(test)]
mod tests;

const SERVICES: [&str; 5] = ["netease", "lx", "mygo", "musicnest", "radio"];
const HOSTS: [(&str, &str); 2] = [
    ("desktop.nshpkg", "tech.yunn.desktop"),
    ("android.nshpkg", "tech.yunn.android"),
];
const MAX_PACKAGE: u64 = 64 * 1024;
const MAX_RAW: u64 = 256 * 1024;
const WINDOW: u64 = 600;

fn pinned_root() -> Result<PublicKey> {
    let key = hex::decode(include_str!("../../../../pages.pub").trim())?;
    Ok(PublicKey::from_base64(&STANDARD.encode(key))?)
}

/// Base 100,000 preserves semantic version ordering. Offset by one so even
/// 0.0.0 has a positive build; 100,000³ is below `Number.MAX_SAFE_INTEGER`.
fn app(slug: &str, version: &str) -> Result<App> {
    ensure!(SERVICES.contains(&slug), "unsupported service");
    let mut parts = version.split('.');
    let mut build = 0;
    for _ in 0..3 {
        let part = parts.next().context("expected X.Y.Z")?;
        let n: u64 = part.parse()?;
        ensure!(n < 100_000 && n.to_string() == part, "invalid version");
        build = build * 100_000 + n;
    }
    ensure!(parts.next().is_none(), "expected X.Y.Z");
    Ok(App {
        id: format!("tech.yunn.{slug}.page"),
        name: slug.to_owned(),
        version: version.to_owned(),
        build: build + 1,
    })
}

fn read(file: &Path, max: u64) -> Result<Vec<u8>> {
    let meta = file
        .symlink_metadata()
        .with_context(|| file.display().to_string())?;
    ensure!(
        meta.is_file() && (1..=max).contains(&meta.len()),
        "invalid file: {}",
        file.display()
    );
    let mut bytes = Vec::new();
    fs::File::open(file)?
        .take(max + 1)
        .read_to_end(&mut bytes)?;
    ensure!(bytes.len() as u64 == meta.len(), "file size changed");
    Ok(bytes)
}

fn extension(host: &str) -> Extension {
    Extension::new(host, ApiVersion::new(1, 0))
}

/// Mirror `plugins/native_page.rs` and require one identical compiled module and
/// one ephemeral signing key across hosts. Never evaluate the verified source.
fn verify(dir: &Path, expected: &App, root: PublicKey) -> Result<()> {
    let mut trust = TrustStore::new();
    trust.add_root(root);
    let mut first = None;
    for (file, host) in HOSTS {
        let bytes = read(&dir.join(file), MAX_PACKAGE)?;
        ensure!(
            nsh_package::raw_size(&bytes)? <= MAX_RAW,
            "oversized raw page"
        );
        let page = trust.verify(&bytes, "").context("untrusted page")?;
        ensure!(
            page.app == *expected,
            "page identity/version/build mismatch"
        );
        ensure!(page.extension == Some(extension(host)), "wrong host/API");
        ensure!(
            page.capabilities == Some(json!({})),
            "expected empty capabilities"
        );
        ensure!(
            page.requirements == Requirements::new(nsh_package::RUNTIME_VERSION)
                && page.assets.is_empty()
                && page.ignored.is_empty()
                && page.source_map.is_none()
                && page.bytecode().is_none()
                && !page.source.trim().is_empty(),
            "expected a source-only extension"
        );
        // `bytecode()` alone would hide bytecode for a different runtime.
        // Inspect the authenticated file table and the exact certificate scope.
        let header = serde_json::to_value(nsh_package::verify_signature(&bytes)?)?;
        ensure!(
            header["files"]
                .as_array()
                .is_some_and(|files| files.len() == 1),
            "unexpected module sidecars"
        );
        let body = header["certificate"]["body"]
            .as_str()
            .context("missing release certificate")?;
        let cert: serde_json::Value = serde_json::from_slice(&STANDARD.decode(body)?)?;
        let start = cert["notBefore"]
            .as_u64()
            .context("missing signing window")?;
        let end = cert["notAfter"]
            .as_u64()
            .context("missing signing window")?;
        ensure!(
            cert["apps"] == json!([expected.id]) && end.checked_sub(start) == Some(WINDOW),
            "unexpected certificate scope"
        );
        let module = (cert, page.source);
        if let Some(other) = &first {
            ensure!(*other == module, "mismatched host packages");
        } else {
            first = Some(module);
        }
    }
    Ok(())
}

fn package(dir: &Path, app: &App, source: &str, root: &SecretKey) -> Result<()> {
    ensure!(
        !source.trim().is_empty() && source.len() as u64 <= MAX_RAW,
        "invalid module size"
    );
    let key = SecretKey::generate()?;
    let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
    // Only this page, never a wildcard. NSH checks signing time, not install time.
    let cert = nsh_package::certify(
        root,
        &key.public(),
        std::slice::from_ref(&app.id),
        now,
        now + WINDOW,
    );
    let dest = dir.join(&app.name);
    fs::create_dir(&dest)?;
    for (file, host) in HOSTS {
        let contents = Contents::new(app.clone(), source)
            .extension(extension(host))
            .capabilities(json!({}));
        fs::write(dest.join(file), nsh_package::build(&contents, &key, &cert)?)?;
    }
    verify(&dest, app, root.public())
}

// The destination becomes visible only after the entire requested set verifies.
fn stage(out: &Path, write: impl FnOnce(&Path) -> Result<()>) -> Result<()> {
    let parent = out.parent().context("output directory required")?;
    let temp = tempfile::tempdir_in(parent)?;
    write(temp.path())?;
    fs::rename(temp.path(), out).context("use a new or empty output directory")?;
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let Some((cmd, args)) = args.split_first() else {
        bail!("expected a command")
    };
    match (cmd.as_str(), args) {
        ("verify", [slug, version, dir, roots @ ..]) if roots.len() <= 1 => {
            let root = if let Some(file) = roots.first() {
                PublicKey::from_base64(std::str::from_utf8(&read(Path::new(file), 128)?)?)?
            } else {
                pinned_root()?
            };
            verify(Path::new(dir), &app(slug, version)?, root)
        }
        #[cfg(feature = "compiler")]
        ("compile", [services, slug, version, file]) => {
            compiler::compile(Path::new(services), slug, version, Path::new(file))
        }
        #[cfg(feature = "compiler")]
        ("dev", [services, out, slugs @ ..]) if slugs.len() <= 1 => compiler::dev(
            Path::new(services),
            Path::new(out),
            slugs.first().map(String::as_str),
        ),
        #[cfg(not(feature = "compiler"))]
        ("sign", [slug, version, file, out]) => {
            signing::sign(slug, version, Path::new(file), Path::new(out))
        }
        _ => bail!(
            "verify SLUG VERSION DIR [ROOT.pub] | compile SERVICES SLUG VERSION PAGE.js | dev SERVICES OUT [SLUG] | sign SLUG VERSION PAGE.js OUT (signer only)"
        ),
    }
}
