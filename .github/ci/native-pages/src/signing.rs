//! Only linked into the compiler-free program. CI invokes this binary directly,
//! never via Cargo, in a job with neither a checkout nor a plugin build.
use crate::{EFFECTS, MAX_RAW, app, dev_root, package, pinned_root, read, stage, verified_module};
use anyhow::{Context, Result, ensure};
use base64::{Engine as _, engine::general_purpose::STANDARD};
use ed25519_dalek::{SigningKey, pkcs8::DecodePrivateKey as _};
use nsh_package::{PublicKey, SecretKey};
use std::{env, fs::File, io::Write as _, path::Path};
use zeroize::Zeroizing;

fn root(pem: &str, expected: PublicKey) -> Result<SecretKey> {
    let key = SigningKey::from_pkcs8_pem(pem.trim())
        .ok()
        .context("expected Ed25519 PKCS#8 PEM")?;
    let seed = Zeroizing::new(STANDARD.encode(key.as_bytes()));
    let root = SecretKey::from_base64(&seed)?;
    ensure!(root.public() == expected, "unexpected page signing key");
    Ok(root)
}

/// Public CI never uploads raw TSX or a standalone JS module. Recover the
/// preflighted module before signing, then CI checks its compiler-pinned hash.
pub(super) fn prepare_effects(version: &str, candidate: &Path, file: &Path) -> Result<()> {
    let source = verified_module(
        &candidate.join(EFFECTS),
        &app(EFFECTS, version)?,
        dev_root(&candidate.join("pages.pub"))?,
    )?;
    File::create_new(file)?.write_all(source.as_bytes())?;
    Ok(())
}

pub(super) fn sign(slug: &str, version: &str, file: &Path, out: &Path) -> Result<()> {
    let page = app(slug, version)?;
    let source = String::from_utf8(read(file, MAX_RAW)?).context("expected UTF-8 module")?;
    let pem = Zeroizing::new(
        env::var("NATIVE_PAGES_SIGNING_KEY")
            .ok()
            .context("missing page signing key")?,
    );
    let key = root(&pem, pinned_root()?)?;
    drop(pem);
    stage(out, |dir| package(dir, &page, &source, &key))
}

#[cfg(test)]
#[test]
fn pkcs8_must_match_the_pinned_root() -> Result<()> {
    use ed25519_dalek::pkcs8::{EncodePrivateKey as _, spki::der::pem::LineEnding};
    let fixture = SigningKey::from_bytes(&[42; 32]);
    let pem = fixture.to_pkcs8_pem(LineEnding::LF)?;
    let public = PublicKey::from_base64(&STANDARD.encode(fixture.verifying_key().as_bytes()))?;
    assert_eq!(root(&pem, public)?.public(), public);
    assert!(root(&pem, pinned_root()?).is_err());
    assert!(root("not a key", public).is_err());
    Ok(())
}
