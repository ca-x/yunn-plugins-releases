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
    for slug in ["lyrics", "radio.page", "../lx", ""] {
        assert!(app(slug, "1.2.3").is_err());
    }
    Ok(())
}

#[test]
fn exact_scope_and_distinct_ephemeral_keys_for_all_services() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let root = SecretKey::generate()?;
    let mut trust = TrustStore::new();
    trust.add_root(root.public());
    let mut keys = std::collections::HashSet::new();
    for slug in SERVICES {
        let page = app(slug, "1.0.0")?;
        package(temp.path(), &page, MODULE, &root)?;
        let dir = temp.path().join(slug);
        assert_eq!(fs::read_dir(&dir)?.count(), 2);
        let mut key = None;
        for (file, host) in HOSTS {
            let verified = trust.verify(&fs::read(dir.join(file))?, "")?;
            assert_eq!(verified.app.id, format!("tech.yunn.{slug}.page"));
            assert_eq!(verified.extension, Some(extension(host)));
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
