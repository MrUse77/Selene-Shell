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

    function test_release_payload_is_read_defensively() {
        compare(VersionLogic.tagFromRelease({ tag_name: "v0.3.0" }), "v0.3.0");
        compare(VersionLogic.tagFromRelease({}), "");
        compare(VersionLogic.tagFromRelease(null), "");
        compare(VersionLogic.tagFromRelease({ tag_name: 42 }), "");

        compare(VersionLogic.urlFromRelease({ html_url: "https://x/y" }), "https://x/y");
        compare(VersionLogic.urlFromRelease({}), "");
        compare(VersionLogic.urlFromRelease(undefined), "");
    }
}
