import QtQuick
import QtTest
import "../../Services/ChargeLimitLogic.js" as ChargeLimitLogic

// Tests deterministas de la proyección pura del tope de carga (S9). El módulo
// bajo prueba no importa Qt ni nada del shell: cubre los dos mecanismos reales
// (S11), la confirmación por lectura (S12), los estados de la fila
// (S2/S3/S4/S6) y el plan de escritura (S5/S7) sin levantar la shell.
// Se ejecutan con:
//   QT_QPA_PLATFORM=offscreen qmltestrunner -input tests/charge-limit/tst_charge_limit_logic.qml -import .
TestCase {
    id: root
    name: "ChargeLimitLogic"

    function test_conf_path_is_the_declared_tlp_drop_in() {
        compare(ChargeLimitLogic.CONF_PATH, "/etc/tlp.d/50-selene-charge.conf");
    }

    // S8: el setting acepta ruta sysfs, dispositivo o nombre de mecanismo.
    // Solo caracteres seguros; cualquier otra cosa cae a autodetección ("").
    function test_config_normalization_accepts_only_safe_characters() {
        compare(ChargeLimitLogic.normalizeConfig("/sys/class/power_supply/BAT0/charge_control_end_threshold"),
                "/sys/class/power_supply/BAT0/charge_control_end_threshold");
        compare(ChargeLimitLogic.normalizeConfig("/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode"),
                "/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode");
        compare(ChargeLimitLogic.normalizeConfig("BAT0"), "BAT0");
        compare(ChargeLimitLogic.normalizeConfig("ideapad_acpi"), "ideapad_acpi");
        compare(ChargeLimitLogic.normalizeConfig("  k10temp "), "k10temp");
    }

    function test_config_normalization_rejects_unsafe_and_non_string() {
        compare(ChargeLimitLogic.normalizeConfig("x; rm -rf /"), "");
        compare(ChargeLimitLogic.normalizeConfig("a`b"), "");
        compare(ChargeLimitLogic.normalizeConfig("a$b"), "");
        compare(ChargeLimitLogic.normalizeConfig("a b"), "");
        compare(ChargeLimitLogic.normalizeConfig("a'b"), "");
        compare(ChargeLimitLogic.normalizeConfig(42), "");
        compare(ChargeLimitLogic.normalizeConfig(null), "");
        compare(ChargeLimitLogic.normalizeConfig(undefined), "");
        compare(ChargeLimitLogic.normalizeConfig(""), "");
    }

    // S11: el mecanismo sale del control detectado, no al revés.
    function test_mechanism_derivation_from_control_path() {
        compare(ChargeLimitLogic.mechanismFor(
            "/sys/class/power_supply/BAT0/charge_control_end_threshold"), "percent");
        compare(ChargeLimitLogic.mechanismFor(
            "/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode"),
            "conservation");
        compare(ChargeLimitLogic.mechanismFor("/sys/class/power_supply/BAT0/"),
            "percent");
        compare(ChargeLimitLogic.mechanismFor(""), "percent");
        compare(ChargeLimitLogic.mechanismFor(null), "percent");
    }

    // S11: la línea del script de lectura es
    //   "<ruta> <valor> <mecanismo> <batería>"
    // y el booleano de conservation mode se lee como 0/1, nunca como porcentaje.
    function test_read_line_percent_mechanism() {
        const read = ChargeLimitLogic.parseReadLine(
            "/sys/class/power_supply/BAT0/charge_control_end_threshold 80 percent BAT0");
        compare(read.supported, true);
        compare(read.readFailed, false);
        compare(read.value, 80);
        compare(read.mechanism, "percent");
        compare(read.bat, "BAT0");
        compare(read.path, "/sys/class/power_supply/BAT0/charge_control_end_threshold");
    }

    function test_read_line_conservation_mechanism_boolean() {
        const on = ChargeLimitLogic.parseReadLine(
            "/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode 1 conservation BAT0");
        compare(on.supported, true);
        compare(on.readFailed, false);
        compare(on.value, 1);
        compare(on.mechanism, "conservation");
        compare(on.bat, "BAT0");

        const off = ChargeLimitLogic.parseReadLine(
            "/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode 0 conservation BAT0");
        compare(off.value, 0);
        compare(off.readFailed, false);
    }

    function test_read_line_conservation_rejects_non_boolean_values() {
        const bad = ChargeLimitLogic.parseReadLine(
            "/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode 80 conservation BAT0");
        compare(bad.supported, true);
        compare(bad.readFailed, true);
        compare(bad.value, null);
    }

    function test_read_line_detected_but_unreadable_is_not_a_real_value() {
        const read = ChargeLimitLogic.parseReadLine(
            "/sys/class/power_supply/BAT0/charge_control_end_threshold - percent BAT0");
        compare(read.supported, true);
        compare(read.readFailed, true);
        compare(read.value, null);
        compare(read.mechanism, "percent");
        compare(read.bat, "BAT0");
    }

    function test_read_line_absence_or_garbage_means_no_control() {
        compare(ChargeLimitLogic.parseReadLine("").supported, false);
        compare(ChargeLimitLogic.parseReadLine(null).supported, false);
        compare(ChargeLimitLogic.parseReadLine("una-sola-columna").supported, false);
        compare(ChargeLimitLogic.parseReadLine("path 80 percent").supported, false);
        compare(ChargeLimitLogic.parseReadLine("path 80 percent BAT0 extra").supported, false);
        compare(ChargeLimitLogic.parseReadLine("path 101 percent BAT0").readFailed, true);
        compare(ChargeLimitLogic.parseReadLine("path abc percent BAT0").readFailed, true);
        compare(ChargeLimitLogic.parseReadLine("path 80 otro BAT0").supported, false);
    }

    // S11: la clave TLP sale del nombre de la batería; la ruta del control
    // (VPC* de IdeaPad no lleva BAT) es solo el fallback.
    function test_tlp_key_derivation_from_battery_name() {
        compare(ChargeLimitLogic.tlpKeyFor("BAT0", ""), "STOP_CHARGE_THRESH_BAT0");
        compare(ChargeLimitLogic.tlpKeyFor("BAT1", ""), "STOP_CHARGE_THRESH_BAT1");
        compare(ChargeLimitLogic.tlpKeyFor("", "/sys/class/power_supply/BAT1/charge_control_end_threshold"),
                "STOP_CHARGE_THRESH_BAT1");
        compare(ChargeLimitLogic.tlpKeyFor("BAT0", "/sys/class/power_supply/BAT9/x"),
                "STOP_CHARGE_THRESH_BAT0");
        // Sin batería identificable: clave global (comportamiento de TLP).
        compare(ChargeLimitLogic.tlpKeyFor("", "/sys/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode"),
                "STOP_CHARGE_THRESH");
        compare(ChargeLimitLogic.tlpKeyFor("", ""), "STOP_CHARGE_THRESH");
        compare(ChargeLimitLogic.tlpKeyFor(null, null), "STOP_CHARGE_THRESH");
    }

    // El tope de conservación porcentual: entero 20..99; 100 significa "sin tope".
    function test_limit_validation_bounds() {
        verify(ChargeLimitLogic.isValidLimit(20));
        verify(ChargeLimitLogic.isValidLimit(80));
        verify(ChargeLimitLogic.isValidLimit(99));
        verify(!ChargeLimitLogic.isValidLimit(19));
        verify(!ChargeLimitLogic.isValidLimit(100));
        verify(!ChargeLimitLogic.isValidLimit(80.5));
        verify(!ChargeLimitLogic.isValidLimit("80"));
        verify(!ChargeLimitLogic.isValidLimit(NaN));
    }

    function test_limit_from_env_falls_back_to_default() {
        compare(ChargeLimitLogic.limitFromEnv("60", 80), 60);
        compare(ChargeLimitLogic.limitFromEnv("  70 ", 80), 70);
        compare(ChargeLimitLogic.limitFromEnv("", 80), 80);
        compare(ChargeLimitLogic.limitFromEnv("abc", 80), 80);
        compare(ChargeLimitLogic.limitFromEnv("101", 80), 80);
        compare(ChargeLimitLogic.limitFromEnv(undefined, 80), 80);
        compare(ChargeLimitLogic.limitFromEnv(null, 80), 80);
    }

    // S12: la comparación ocurre cuando llega la lectura, no después de
    // lanzarla. Sin escritura en curso no hay confirmación que evaluar; una
    // lectura sin valor (o sin matchear) sigue pendiente.
    function test_confirm_resolves_only_when_a_matching_read_arrives() {
        compare(ChargeLimitLogic.confirmState(false, 80, 80), null);
        compare(ChargeLimitLogic.confirmState(null, 80, 80), null);
        // Recién lanzada la escritura no hay lectura: pendiente, nunca éxito.
        compare(ChargeLimitLogic.confirmState(true, 80, null), "pending");
        compare(ChargeLimitLogic.confirmState(true, 80, -1), "pending");
        compare(ChargeLimitLogic.confirmState(true, 80, 60), "pending");
        // La lectura que matchea el objetivo confirma.
        compare(ChargeLimitLogic.confirmState(true, 80, 80), "confirmed");
        compare(ChargeLimitLogic.confirmState(true, 1, 1), "confirmed");
        compare(ChargeLimitLogic.confirmState(true, 0, 0), "confirmed");
        compare(ChargeLimitLogic.confirmState(true, 0, 1), "pending");
    }

    // Proyección de la fila: los cuatro estados del diseño 01 (S2/S3/S4/S6)
    // por mecanismo.
    function test_project_unsupported_shows_text_block_without_switch() {
        const p = ChargeLimitLogic.project({ supported: false });
        compare(p.state, "unsupported");
        compare(p.editable, false);
        compare(p.checked, null);
        verify(p.sub !== "");
    }

    function test_project_unreadable_never_shows_stale_value_as_current() {
        const p = ChargeLimitLogic.project({
            supported: true, readFailed: true, value: null, mechanism: "percent",
            onAc: true, writing: false
        });
        compare(p.state, "unreadable");
        compare(p.editable, false);
        compare(p.checked, null);
        verify(p.reason !== "");
    }

    function test_project_percent_mechanism_ready_and_reflects_limit() {
        const on = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 80, mechanism: "percent",
            onAc: true, writing: false
        });
        compare(on.state, "ready");
        compare(on.editable, true);
        compare(on.checked, true);
        verify(on.sub.indexOf("80") !== -1);

        const off = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 100, mechanism: "percent",
            onAc: true, writing: false
        });
        compare(off.state, "ready");
        compare(off.checked, false);
    }

    // S11: conservation mode es un booleano de IdeaPad; la copia dice qué es
    // el mecanismo y no inventa un porcentaje.
    function test_project_conservation_mechanism_boolean_and_copy() {
        const on = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 1, mechanism: "conservation",
            onAc: true, writing: false
        });
        compare(on.state, "ready");
        compare(on.checked, true);
        verify(on.sub.indexOf("IdeaPad") !== -1);
        verify(on.sub.indexOf("%") === -1);

        const off = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 0, mechanism: "conservation",
            onAc: true, writing: false
        });
        compare(off.checked, false);
        verify(off.sub.toLowerCase().indexOf("conservaci") !== -1);
        verify(off.sub.indexOf("%") === -1);
    }

    // S3: sin cargador se muestra el valor real pero el switch queda inerte,
    // con el motivo junto al control (para ambos mecanismos).
    function test_project_without_ac_shows_value_but_is_not_editable() {
        const percent = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 80, mechanism: "percent",
            onAc: false, writing: false
        });
        compare(percent.state, "noAc");
        compare(percent.editable, false);
        compare(percent.checked, true);
        verify(percent.reason.indexOf("cargador") !== -1);
        verify(percent.sub.indexOf("80") !== -1);

        const conservation = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 1, mechanism: "conservation",
            onAc: false, writing: false
        });
        compare(conservation.state, "noAc");
        compare(conservation.checked, true);
        verify(conservation.reason.indexOf("cargador") !== -1);
        verify(conservation.sub.indexOf("IdeaPad") !== -1);
    }

    // S12: mientras la relectura confirma, el estado es "confirming" y
    // editable sigue en falso.
    function test_project_writing_is_confirming_and_not_editable() {
        const p = ChargeLimitLogic.project({
            supported: true, readFailed: false, value: 80, mechanism: "percent",
            onAc: true, writing: true
        });
        compare(p.state, "confirming");
        compare(p.editable, false);
        compare(p.checked, true);
        verify(p.reason !== "");
    }

    // S5: plan de escritura como argv para Commands.argv(); nunca sysfs directo.
    function test_write_args_percent_shape_and_validation() {
        const ok = ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 80);
        compare(ok.ok, true);
        compare(ok.args.length, 7);
        compare(ok.args[0], "sh");
        compare(ok.args[1], "-c");
        verify(ok.args[2].indexOf("tlp start") !== -1);
        compare(ok.args[3], "selene-charge-write");
        compare(ok.args[4], "STOP_CHARGE_THRESH_BAT0");
        compare(ok.args[5], "80");
        compare(ok.args[6], ChargeLimitLogic.CONF_PATH);
    }

    // S11: conservation mode escribe 1/0, nunca un porcentaje.
    function test_write_args_conservation_writes_boolean() {
        const on = ChargeLimitLogic.writeArgs("conservation", "STOP_CHARGE_THRESH_BAT0", 1);
        compare(on.ok, true);
        compare(on.args[5], "1");
        const off = ChargeLimitLogic.writeArgs("conservation", "STOP_CHARGE_THRESH_BAT0", 0);
        compare(off.ok, true);
        compare(off.args[5], "0");
        // Un porcentaje no significa nada para el booleano.
        verify(!ChargeLimitLogic.writeArgs("conservation", "STOP_CHARGE_THRESH_BAT0", 80).ok);
        verify(!ChargeLimitLogic.writeArgs("conservation", "STOP_CHARGE_THRESH_BAT0", 100).ok);
        // Y un booleano no significa nada para los umbrales porcentuales.
        verify(!ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 1).ok);
        verify(!ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 0).ok);
        verify(!ChargeLimitLogic.writeArgs("otro", "STOP_CHARGE_THRESH_BAT0", 80).ok);
    }

    function test_write_args_percent_allows_100_to_remove_the_limit() {
        const off = ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 100);
        compare(off.ok, true);
        compare(off.args[5], "100");
    }

    function test_write_args_rejects_bad_key_and_bad_value() {
        compare(ChargeLimitLogic.writeArgs("percent", "", 80).ok, false);
        compare(ChargeLimitLogic.writeArgs("percent", "STOP\nCHARGE", 80).ok, false);
        compare(ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 50.5).ok, false);
        compare(ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 10).ok, false);
        compare(ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", 150).ok, false);
        compare(ChargeLimitLogic.writeArgs("percent", "STOP_CHARGE_THRESH_BAT0", "80").ok, false);
    }

    // S7: persistencia con rollback — el script respalda el conf previo,
    // restaura al fallar tlp y escribe solo el archivo declarado.
    function test_write_script_backs_up_and_rolls_back() {
        const script = ChargeLimitLogic.writeScript();
        verify(script.indexOf("cp -a") !== -1);          // backup previo
        verify(script.indexOf(".bak") !== -1);           // copia conservada
        verify(script.indexOf("tlp start") !== -1);      // aplica con TLP
        verify(script.indexOf("mv \"$bak\" \"$conf\"") !== -1); // rollback
        verify(script.indexOf("rm -f \"$conf\"") !== -1); // rollback sin backup
        // Escritura atómica: el destino del printf es el temporal y el conf se
        // reemplaza con mv. Escribir directo al conf lo truncaba antes de saber
        // si el contenido entraba, así que un fallo dejaba el drop-in a medias.
        verify(script.indexOf('printf \'%s=%s\\n\' "$1" "$2" > "$tmp"') !== -1);
        verify(script.indexOf("mv -f \"$tmp\" \"$conf\"") !== -1);
        verify(script.indexOf(' > "$conf"') === -1);
        // Un respaldo fallido no deja un .bak vacío mintiendo sobre el estado.
        verify(script.indexOf('rm -f "$bak"; exit 4') !== -1);
        // La escritura solo toca el conf declarado, nunca sysfs:
        verify(script.indexOf("charge_control") === -1);
        verify(script.indexOf("conservation") === -1);
        verify(script.indexOf("/sys/") === -1);
    }
}
