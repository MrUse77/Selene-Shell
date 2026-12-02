import QtQuick
import QtTest
import "../../Services/VersionLogic.js" as VersionLogic

// Tests deterministas del versionado: parseo de tags, comparación y la
// decisión de "hay una versión más nueva".
// Se ejecutan con: QT_QPA_PLATFORM=offscreen qmltestrunner -input tests/version-check -import .
TestCase {
    id: root
    name: "VersionLogic"

    function test_parse_accepts_tag_and_plain_and_ignores_suffix() {
        const plain = VersionLogic.parse("0.1.0");
        compare(plain.major, 0);
        compare(plain.minor, 1);
        compare(plain.patch, 0);

        const tag = VersionLogic.parse("v1.2.3");
        compare(tag.major, 1);
        compare(tag.minor, 2);
        compare(tag.patch, 3);

        const suffix = VersionLogic.parse("v1.2.3-rc1");
        compare(suffix.patch, 3);

        compare(VersionLogic.parse(""), null);
        compare(VersionLogic.parse("sin version"), null);
        compare(VersionLogic.parse(null), null);
        compare(VersionLogic.parse(undefined), null);
    }

    function test_compare_orders_by_each_field() {
        verify(VersionLogic.compare("0.2.0", "0.1.9") > 0, "minor manda sobre patch");
        verify(VersionLogic.compare("1.0.0", "0.9.9") > 0, "major manda sobre el resto");
        verify(VersionLogic.compare("0.1.1", "0.1.0") > 0);
        compare(VersionLogic.compare("0.1.0", "v0.1.0"), 0, "el prefijo v no cambia nada");
        verify(VersionLogic.compare("0.1.0", "0.2.0") < 0);
    }

    function test_unknown_versions_never_claim_an_update() {
        verify(!VersionLogic.isNewer("", "0.1.0"));
        verify(!VersionLogic.isNewer("0.2.0", ""));
        verify(!VersionLogic.isNewer(null, "0.1.0"));
        verify(!VersionLogic.isNewer("0.2.0", null));
        compare(VersionLogic.compare("", "0.1.0"), null, "sin datos no hay orden");
    }

    function test_newer_only_when_strictly_greater() {
        verify(VersionLogic.isNewer("0.2.0", "0.1.0"));
        verify(!VersionLogic.isNewer("0.1.0", "0.1.0"), "la misma versión no es actualización");
        verify(!VersionLogic.isNewer("0.0.9", "0.1.0"));
    }

    function test_the_update_check_can_be_turned_off() {
        compare(VersionLogic.envFlag("0", true), false, "0 apaga");
        compare(VersionLogic.envFlag("false", true), false);
        compare(VersionLogic.envFlag("off", true), false);
        compare(VersionLogic.envFlag("1", false), true, "1 prende");
        compare(VersionLogic.envFlag("TRUE", false), true, "el caso no importa");
        compare(VersionLogic.envFlag("", false), false, "vacío deja el fallback");
        compare(VersionLogic.envFlag(undefined, true), true, "ausente deja el fallback");
        compare(VersionLogic.envFlag("quizas", true), true, "basura deja el fallback");
    }

    function test_a_prerelease_is_never_offered_as_an_update() {
        verify(!VersionLogic.isNewer("v0.3.0-rc1", "0.2.0"),
               "un release candidate no es una actualizacion");
        verify(!VersionLogic.isNewer("0.3.0-beta.1", "0.2.0"));
        verify(VersionLogic.isNewer("v0.3.0", "0.2.0"), "una version estable si");
    }

    function test_only_this_repositorys_release_urls_are_trusted() {
        verify(VersionLogic.isTrustedReleaseUrl(
                   "https://github.com/MrUse77/Selene-Shell/releases/tag/v0.2.0"));
        verify(!VersionLogic.isTrustedReleaseUrl("https://evil.example/releases/tag/v0.2.0"),
               "otro host no se abre");
        verify(!VersionLogic.isTrustedReleaseUrl(
                   "http://github.com/MrUse77/Selene-Shell/releases/tag/v0.2.0"),
               "sin https no se abre");
        verify(!VersionLogic.isTrustedReleaseUrl(
                   "https://github.com/MrUse77/Selene-Shell.evil/releases/tag/v0.2.0"),
               "un host que solo empieza igual no alcanza");
        verify(!VersionLogic.isTrustedReleaseUrl(""));
        verify(!VersionLogic.isTrustedReleaseUrl(null));
    }

    function test_release_payload_drops_an_untrusted_url() {
        const release = { tag_name: "v0.2.0", html_url: "https://evil.example/x" };

        compare(VersionLogic.urlFromRelease(release), "",
                "una url que no es del repo no llega al dashboard");
        compare(VersionLogic.tagFromRelease(release), "v0.2.0");
    }

    function test_release_payload_is_read_defensively() {
        compare(VersionLogic.tagFromRelease({ tag_name: "v0.3.0" }), "v0.3.0");
        compare(VersionLogic.tagFromRelease({}), "");
        compare(VersionLogic.tagFromRelease(null), "");
        compare(VersionLogic.tagFromRelease({ tag_name: 42 }), "");

        // La URL sólo se entrega si es de este repositorio (#44): una ajena sale
        // vacía, así que el dashboard no tiene qué abrir.
        const trusted = "https://github.com/MrUse77/Selene-Shell/releases/tag/v0.3.0";
        compare(VersionLogic.urlFromRelease({ html_url: trusted }), trusted);
        compare(VersionLogic.urlFromRelease({ html_url: "https://x/y" }), "");
        compare(VersionLogic.urlFromRelease({}), "");
        compare(VersionLogic.urlFromRelease(undefined), "");
    }
}
