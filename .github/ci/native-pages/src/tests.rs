use super::*;

const MODULE: &str = "export default function activate() { throw Error('never run'); }";

#[test]
fn canonical_monotonic_builds() -> Result<()> {
    let mut last = 0;
    for version in [
        "0.0.0",
        "0.2.3",
        "0.2.4",
        "0.2.99999",
        "0.3.0",
        "0.99999.99999",
        "1.0.0",
        "99999.99999.99999",
    ] {
        let build = app("netease", version)?.build;
        assert!(build > last && build < (1 << 53));
        last = build;
    }
    for version in [
        "1.2",
        "1.2.3.4",
        "01.2.3",
        "1.2.3-beta",
        "1.+2.3",
        "1.2.100000",
    ] {
        assert!(app("netease", version).is_err());
    }
    for slug in ["lyric", "lyrics.page", "radio.page", "../lx", ""] {
        assert!(app(slug, "1.2.3").is_err());
    }
    for old in ["0.0.99999", "0.1.0"] {
        assert!(app(LYRICS, old).is_err());
    }
    let first = app(LYRICS, "0.1.1")?;
    assert_eq!(first.id, "tech.yunn.lyrics.page");
    assert_eq!(first.build, 100_002);
    assert!(app(LYRICS, "0.2.0")?.build > first.build);
    for slug in ["lyricstyles", "players"] {
        assert!(app(slug, "0.0.99999").is_err());
        let page = app(slug, "0.1.0")?;
        assert_eq!(page.id, format!("tech.yunn.{slug}.page"));
        assert_eq!(page.name, slug);
        assert_eq!(page.build, 100_001);
        assert!(app(slug, "0.1.1")?.build > page.build);
    }
    Ok(())
}

#[test]
fn exact_scope_and_distinct_ephemeral_keys_for_all_pages() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = SecretKey::generate()?;
    let mut trust = TrustStore::new();
    trust.add_root(root.public());
    let mut keys = std::collections::HashSet::new();
    for slug in DEFAULT_SERVICES
        .into_iter()
        .chain([LYRICS, LYRIC_STYLES, PLAYERS, EFFECTS])
    {
        let page = app(slug, "1.0.0")?;
        package(temp.path(), &page, MODULE, &root)?;
        let dir = temp.path().join(slug);
        assert_eq!(fs::read_dir(&dir)?.count(), 2);
        let mut key = None;
        for (file, host) in HOSTS {
            let verified = trust.verify(&fs::read(dir.join(file))?, "")?;
            assert_eq!(verified.app.id, format!("tech.yunn.{slug}.page"));
            assert_eq!(verified.extension, Some(extension(host)));
            assert_eq!(verified.capabilities, Some(json!({})));
            assert_eq!(verified.source, MODULE);
            if let Some(prev) = key.replace(verified.key_id.clone()) {
                assert_eq!(verified.key_id, prev);
            } else {
                assert!(keys.insert(verified.key_id));
            }
        }
    }
    Ok(())
}

#[test]
fn page_only_services_require_exactly_two_matching_packages() -> Result<()> {
    check_page_only_pair(LYRIC_STYLES, PLAYERS)?;
    check_page_only_pair(PLAYERS, LYRIC_STYLES)
}

fn check_page_only_pair(slug: &str, other: &str) -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = SecretKey::generate()?;
    let expected = app(slug, "0.1.1")?;
    package(temp.path(), &expected, MODULE, &root)?;
    let pages = temp.path().join(slug);
    let check = || verify(&pages, &expected, root.public());
    check()?;
    assert!(verify(&pages, &app(other, "0.1.1")?, root.public()).is_err());
    assert!(verify(&pages, &app(LYRICS, "0.1.1")?, root.public()).is_err());
    fs::write(pages.join("worker"), "unexpected")?;
    assert!(check().is_err());
    fs::remove_file(pages.join("worker"))?;
    fs::remove_file(pages.join("android.nshpkg"))?;
    assert!(check().is_err());
    fs::copy(pages.join("desktop.nshpkg"), pages.join("android.nshpkg"))?;
    assert!(check().is_err());

    // Like the host, require a delegated page key even for a matching pair.
    let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
    let cert = nsh_package::certify(
        &root,
        &root.public(),
        std::slice::from_ref(&expected.id),
        now,
        now + WINDOW,
    );
    for (file, host) in HOSTS {
        let page = Contents::new(expected.clone(), MODULE)
            .extension(extension(host))
            .capabilities(json!({}));
        fs::write(pages.join(file), nsh_package::build(&page, &root, &cert)?)?;
    }
    assert!(check().is_err());
    Ok(())
}

#[test]
fn rejects_wrong_root_version_slug_or_host_and_modified_bytes() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = SecretKey::generate()?;
    let expected = app("lx", "1.2.3")?;
    package(temp.path(), &expected, MODULE, &root)?;
    let dir = temp.path().join("lx");
    assert!(verify(&dir, &expected, pinned_root()?).is_err());
    assert!(verify(&dir, &app("lx", "1.2.4")?, root.public()).is_err());
    assert!(verify(&dir, &app("mygo", "1.2.3")?, root.public()).is_err());
    let android = dir.join(HOSTS[1].0);
    let mut bytes = fs::read(&android)?;
    fs::copy(dir.join(HOSTS[0].0), &android)?;
    assert!(verify(&dir, &expected, root.public()).is_err());
    bytes[80] ^= 1;
    fs::write(&android, bytes)?;
    assert!(verify(&dir, &expected, root.public()).is_err());
    fs::write(android, vec![0; 65_537])?;
    assert!(verify(&dir, &expected, root.public()).is_err());
    Ok(())
}

#[test]
fn rejects_signed_but_out_of_policy_extensions() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = SecretKey::generate()?;
    let key = SecretKey::generate()?;
    let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
    let page = app("radio", "0.2.1")?;
    let certify = |scope| nsh_package::certify(&root, &key.public(), &[scope], now, now + WINDOW);
    let cert = certify(page.id.clone());
    let contents = |host: &str| {
        Contents::new(page.clone(), MODULE)
            .extension(extension(host))
            .capabilities(json!({}))
    };
    let dir = temp.path();
    for (name, host) in HOSTS {
        fs::write(
            dir.join(name),
            nsh_package::build(&contents(host), &key, &cert)?,
        )?;
    }
    verify(dir, &page, root.public())?;
    let (file, host) = HOSTS[1];
    let mut wrong = contents(host);
    wrong.app.build += 1;
    for other in [
        wrong,
        contents(host).asset("image.png", vec![1]),
        contents(host).bytecode(vec![1], "other-runtime"),
        contents(host).capabilities(json!({"network":true})),
        Contents::new(page.clone(), "export default 1")
            .extension(extension(host))
            .capabilities(json!({})),
        Contents::new(page.clone(), "a".repeat(262_144))
            .extension(extension(host))
            .capabilities(json!({})),
    ] {
        let bytes = nsh_package::build(&other, &key, &cert)?;
        fs::write(dir.join(file), bytes)?;
        assert!(verify(dir, &page, root.public()).is_err());
    }
    let wildcard = certify("tech.yunn.*".to_owned());
    for (name, host) in HOSTS {
        fs::write(
            dir.join(name),
            nsh_package::build(&contents(host), &key, &wildcard)?,
        )?;
    }
    assert!(verify(dir, &page, root.public()).is_err());
    Ok(())
}

#[cfg(feature = "compiler")]
#[test]
fn compile_single_module_without_evaluation_or_partial_outputs() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let services = tmp.path();
    let js = services.join("page.js");
    let out = services.join("pages");
    let page = services.join("netease/native/Page.tsx");
    fs::create_dir_all(services.join("netease/native"))?;
    fs::write(
        services.join("netease/manifest.json"),
        json!({"id":"tech.yunn.netease", "protocol":2, "version":"0.2.3", "browse":{}}).to_string(),
    )?;
    for bad in [
        "export default function incomplete() {",
        "import './outside'; export default 1;",
        "export default import('outside');",
        "export const page = 1;",
    ] {
        fs::write(&page, bad)?;
        assert!(compiler::compile(services, "netease", "0.2.3", &js).is_err());
        assert!(!js.exists());
    }
    fs::write(
        &page,
        "import { View } from 'nsh'; throw Error('not run'); export default function Page(){return <View/>}",
    )?;
    assert!(compiler::compile(services, "netease", "0.2.4", &js).is_err());
    compiler::compile(services, "netease", "0.2.3", &js)?;
    assert!(!fs::read_to_string(&js)?.contains("<View/>"));
    assert!(compiler::dev(services, &out, None).is_err()); // second slug missing
    assert!(!out.exists());
    compiler::dev(services, &out, Some("netease"))?;
    let public = PublicKey::from_base64(&fs::read_to_string(out.join("pages.pub"))?)?;
    assert!(compiler::dev(services, &out, Some("netease")).is_err());
    verify(&out.join("netease"), &app("netease", "0.2.3")?, public)
}

#[cfg(feature = "compiler")]
#[test]
fn default_dev_needs_only_the_five_services() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let services = tmp.path();
    for slug in ["netease", "lx", "mygo", "musicnest", "radio"] {
        let service = services.join(slug);
        fs::create_dir_all(service.join("native"))?;
        fs::write(service.join("native/Page.tsx"), MODULE)?;
        let manifest = json!({
            "id":format!("tech.yunn.{slug}"), "protocol":2, "version":"0.2.3", "browse":{}
        });
        fs::write(service.join("manifest.json"), manifest.to_string())?;
    }
    let defaults = services.join("defaults");
    compiler::dev(services, &defaults, None)?;
    assert!(!defaults.join(LYRICS).exists());
    assert!(!defaults.join(LYRIC_STYLES).exists());
    assert!(!defaults.join(PLAYERS).exists());
    assert!(!defaults.join(EFFECTS).exists());
    assert_eq!(fs::read_dir(defaults)?.count(), 6); // Five pages and the dev root.
    Ok(())
}

#[cfg(feature = "compiler")]
#[test]
fn lyrics_requires_an_explicit_lyrics_only_service_and_matching_version() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let services = tmp.path();
    let lyrics = services.join(LYRICS);
    fs::create_dir_all(lyrics.join("native"))?;
    let manifest = lyrics.join("manifest.json");
    let js = services.join("page.js");
    let out = services.join("pages");
    let valid = json!({
        "id":"tech.yunn.lyrics", "name":"Lyrics", "protocol":2, "version":"0.1.1",
        "request":["ui"], "settings":[], "lyricSearch":{"version":1,"sources":[{
            "key":"test", "label":["测试", "Test"], "hosts":["example.org"]
        }]}
    });
    fs::write(&manifest, valid.to_string())?;
    assert!(compiler::dev(services, &out, Some(LYRICS)).is_err()); // no page yet
    assert!(!out.exists());
    fs::write(lyrics.join("native/Page.tsx"), MODULE)?;
    assert!(compiler::compile(services, LYRICS, "0.1.2", &js).is_err());
    for (field, value) in [
        ("id", json!("tech.yunn.lx")),
        ("protocol", json!(1)),
        ("version", json!("0.1.0")),
        ("native", json!([])),
        ("browse", json!({"lyrics":true})),
        ("autoHosts", json!({})),
        ("editor", json!({})),
        ("settings", json!([{}])),
        ("request", json!(["ui", "https"])),
        ("lyricStyles", json!({"version":1})),
        ("playerThemes", json!({"version":1})),
        ("lyricSearch", json!(null)),
        ("lyricSearch", json!({"version":1,"sources":[]})),
        ("lyricSearch", json!({"version":2,"sources":[{}]})),
    ] {
        let mut bad = valid.clone();
        bad[field] = value;
        fs::write(&manifest, bad.to_string())?;
        assert!(
            compiler::dev(services, &out, Some(LYRICS)).is_err(),
            "{field}"
        );
        assert!(!out.exists());
    }
    fs::write(manifest, valid.to_string())?;
    compiler::compile(services, LYRICS, "0.1.1", &js)?;
    compiler::dev(services, &out, Some(LYRICS))?;
    assert_eq!(fs::read_dir(&out)?.count(), 2); // Only lyrics and its dev root.
    let pages = out.join(LYRICS);
    let root = dev_root(&out.join("pages.pub"))?;
    assert_eq!(
        verified_module(&pages, &app(LYRICS, "0.1.1")?, root)?,
        fs::read_to_string(js)?
    );
    for other in ["lx", LYRIC_STYLES, PLAYERS, EFFECTS] {
        assert!(verify(&pages, &app(other, "0.1.1")?, root).is_err());
    }
    Ok(())
}

#[cfg(feature = "compiler")]
#[test]
fn lyric_styles_is_an_explicit_page_only_service() -> Result<()> {
    check_page_only_service(
        LYRIC_STYLES,
        "歌词效果 / Lyric styles",
        "lyricStyles",
        "playerThemes",
    )
}

#[cfg(feature = "compiler")]
#[test]
fn players_is_an_explicit_page_only_service() -> Result<()> {
    check_page_only_service(
        PLAYERS,
        "播放器主题 / Player themes",
        "playerThemes",
        "lyricStyles",
    )
}

#[cfg(feature = "compiler")]
fn check_page_only_service(slug: &str, name: &str, capability: &str, other: &str) -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let services = tmp.path();
    let service = services.join(slug);
    fs::create_dir_all(service.join("native"))?;
    let manifest = service.join("manifest.json");
    let js = services.join("page.js");
    let out = services.join("pages");
    let valid = json!({
        "id":format!("tech.yunn.{slug}"), "name":name, "version":"0.1.0",
        "protocol":2, "request":["ui"], "settings":[], (capability):{"version":1}
    });
    fs::write(&manifest, valid.to_string())?;
    assert!(compiler::dev(services, &out, Some(slug)).is_err());
    assert!(!out.exists());
    fs::write(service.join("native/Page.tsx"), MODULE)?;
    assert!(compiler::compile(services, slug, "0.1.1", &js).is_err());
    assert!(!js.exists());
    let reject = |raw: String| -> Result<()> {
        fs::write(&manifest, raw)?;
        assert!(compiler::compile(services, slug, "0.1.0", &js).is_err());
        assert!(!js.exists());
        assert!(compiler::dev(services, &out, Some(slug)).is_err());
        assert!(!out.exists());
        Ok(())
    };
    for (field, value) in [
        ("id", json!("tech.yunn.lyrics")),
        ("name", json!("Lyric styles")),
        ("version", json!("0.0.9")),
        ("protocol", json!(1)),
        ("request", json!(["ui", "https"])),
        ("settings", json!([null])),
        ("worker", json!(false)),
        ("native", json!([])),
        ("browse", json!({})),
        ("lyricSearch", json!({"version":1})),
        (other, json!({"version":1})),
        (capability, json!([1])),
        (capability, json!({"version":2})),
        (capability, json!({"version":1, "sources":[]})),
    ] {
        let mut bad = valid.clone();
        bad[field] = value;
        reject(bad.to_string())?;
    }
    reject(valid.to_string().replace(capability, other))?;
    reject(valid.to_string().replacen('{', "{\"protocol\":1,", 1))?;
    reject(
        valid
            .to_string()
            .replace("{\"version\":1}", "{\"version\":2,\"version\":1}"),
    )?;
    fs::write(manifest, valid.to_string())?;
    compiler::compile(services, slug, "0.1.0", &js)?;
    compiler::dev(services, &out, Some(slug))?;
    assert_eq!(fs::read_dir(&out)?.count(), 2);
    let pages = out.join(slug);
    let root = dev_root(&out.join("pages.pub"))?;
    assert_eq!(
        verified_module(&pages, &app(slug, "0.1.0")?, root)?,
        fs::read_to_string(js)?
    );
    Ok(())
}

#[cfg(feature = "compiler")]
fn effects_manifest() -> serde_json::Value {
    json!({
        "id": "tech.yunn.effects", "version": "4.2.7", "revision": 3,
        "dataTag": "effects-v1.0.9", "dataSha256": "ab".repeat(32)
    })
}

#[cfg(feature = "compiler")]
#[test]
fn effects_is_explicit_and_uses_the_preset_manifest_and_page() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let repo = tmp.path();
    let native = repo.join("presets/native");
    let js = repo.join("page.js");
    let out = repo.join("candidate");
    fs::create_dir_all(&native)?;
    fs::write(native.join("Page.tsx"), MODULE)?;
    fs::write(native.join("manifest.json"), effects_manifest().to_string())?;
    assert!(compiler::compile(repo, EFFECTS, "4.2.6", &js).is_err());
    compiler::compile(repo, EFFECTS, "4.2.7", &js)?;
    compiler::dev(repo, &out, Some(EFFECTS))?;
    let page = app(EFFECTS, "4.2.7")?;
    let public = dev_root(&out.join("pages.pub"))?;
    assert_eq!(
        verified_module(&out.join(EFFECTS), &page, public)?,
        fs::read_to_string(js)?
    );
    assert!(verify(&out.join(EFFECTS), &page, pinned_root()?).is_err());

    let mut future = effects_manifest();
    future["version"] = json!("5.0.0");
    future["revision"] = json!(9_007_199_254_740_991_u64);
    future["dataTag"] = json!("effects-data-v3.2.1");
    fs::write(native.join("manifest.json"), future.to_string())?;
    compiler::compile(repo, EFFECTS, "5.0.0", &repo.join("next.js"))?;
    Ok(())
}

#[cfg(feature = "compiler")]
#[test]
fn rejects_invalid_effects_metadata_before_writing_a_module() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let repo = tmp.path();
    let native = repo.join("presets/native");
    let js = repo.join("page.js");
    fs::create_dir_all(&native)?;
    fs::write(native.join("Page.tsx"), MODULE)?;
    let reject = |manifest: String| -> Result<()> {
        fs::write(native.join("manifest.json"), manifest)?;
        assert!(compiler::compile(repo, EFFECTS, "4.2.7", &js).is_err());
        assert!(!js.exists());
        Ok(())
    };
    for (field, bad) in [
        ("id", json!("tech.yunn.effects.page")),
        ("version", json!("04.2.7")),
        ("revision", json!(2)),
        ("revision", json!(9_007_199_254_740_992_u64)),
        ("revision", json!(3.0)),
        ("revision", json!("3")),
        ("dataTag", json!("effects-v1.2.3/other")),
        ("dataTag", json!("effects-data-v1.2.03")),
        ("dataTag", json!("effects-data-v1.2.4294967296")),
        ("dataTag", json!("other-v1.0.0")),
        ("dataTag", json!("latest")),
        ("dataSha256", json!("AB".repeat(32))),
        ("dataSha256", json!("ab".repeat(31))),
        ("dataSha256", json!("g".repeat(64))),
        ("unknown", json!(true)),
    ] {
        let mut manifest = effects_manifest();
        manifest[field] = bad;
        reject(manifest.to_string())?;
    }
    reject(
        effects_manifest()
            .to_string()
            .replacen('{', "{\"revision\":3,", 1),
    )?;
    reject(
        json!([
            "tech.yunn.effects",
            "4.2.7",
            3,
            "effects-v1.0.9",
            "ab".repeat(32)
        ])
        .to_string(),
    )?;
    let mut missing = effects_manifest();
    missing
        .as_object_mut()
        .context("object fixture")?
        .remove("dataSha256");
    reject(missing.to_string())
}

#[cfg(not(feature = "compiler"))]
#[test]
fn only_extracts_a_verified_effects_pair_to_a_fresh_file() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let dir = tmp.path();
    let js = dir.join("page.js");
    let root = SecretKey::generate()?;
    fs::write(dir.join("pages.pub"), root.public().to_base64())?;
    package(dir, &app(EFFECTS, "2.0.0")?, MODULE, &root)?;
    assert!(signing::prepare_effects("2.0.1", dir, &js).is_err());
    signing::prepare_effects("2.0.0", dir, &js)?;
    assert_eq!(fs::read_to_string(&js)?, MODULE);
    assert!(signing::prepare_effects("2.0.0", dir, &js).is_err());
    fs::remove_file(&js)?;
    fs::write(dir.join("effects/android.nshpkg"), "changed")?;
    assert!(signing::prepare_effects("2.0.0", dir, &js).is_err());
    assert!(!js.exists());
    Ok(())
}
