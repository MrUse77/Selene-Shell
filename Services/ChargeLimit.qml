pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "ChargeLimitLogic.js" as ChargeLimitLogic

// Tope de carga de la batería (TLP): detección declarativa, lectura real y
// escritura por el camino privilegiado (S4/S5/S7/S8/S11).
//
// Singleton registrado en Services/qmldir (S13): una única verdad sobre el
// valor real del sistema, compartida por el popup de cada pantalla.
//
// Detección (S8), misma cadena que tempSensor en Services/Hardware.qml:
//   1. Variable de entorno neutra  SHELL_CHARGE_CONTROL
//   2. Setting del shell           Settings.str("chargeControl")  (shell.json)
//   3. Autodetección               los dos mecanismos reales (S11):
//                                  (a) charge_control_end_threshold bajo
//                                      /sys/class/power_supply/BAT*
//                                  (b) conservation_mode bajo el driver
//                                      ideapad_acpi (id VPC* descubierto)
// La ausencia de control es un estado válido y visible, no un error.
//
// Lectura (S4): el valor vivo sale del sysfs vía `sh -c` acotado (patrón
// _tempScript de Hardware.qml), con mecanismo y batería en la misma línea.
// La lectura fallida es un estado: nunca se muestra el último valor conocido
// como si fuera actual.
//
// Escritura (S5/S7): plan de argv de ChargeLimitLogic.writeArgs + Commands
// (argv() sobre pkexec pineado, launchDetached con sonda). Como el proceso es
// detached y no reporta nada, la confirmación ES la relectura: la comparación
// ocurre donde llega la lectura (S12), y el timer solo cuenta intentos y
// re-lee; si el objetivo nunca aparece, el fallo se dice y el control vuelve
// al valor real (S6).
Item {
    id: root

    // ---- Detección declarativa (S8) ----
    readonly property string _configRaw: Theme.pick(
        Quickshell.env("SHELL_CHARGE_CONTROL"),
        Settings.str("chargeControl"),
        ""
    )
    readonly property string config: ChargeLimitLogic.normalizeConfig(_configRaw)

    // Tope porcentual de conservación (solo mecanismo percent): env neutra
    // SHELL_CHARGE_LIMIT → default 80. 100 significa "sin tope". Para el
    // booleano de IdeaPad no hay número: se escribe 1/0 (S11).
    readonly property int limit: ChargeLimitLogic.limitFromEnv(
        Quickshell.env("SHELL_CHARGE_LIMIT"), 80)

    // pkexec pineado (S5): env neutra → default fijo. El resto del plan
    // (script, clave TLP, valor, conf) viaja como argumentos ya validados.
    readonly property string _pkexec: Theme.pick(
        Quickshell.env("SHELL_PKEXEC_COMMAND"), "/usr/bin/pkexec")

    // ---- Estado de lectura real (S4) ----
    property bool supported: false
    property string mechanism: ""      // "percent" | "conservation"
    property string path: ""
    property string bat: ""
    property string tlpKey: ""
    property int value: -1
    property bool readFailed: false

    // ---- Escritura (S5/S6/S12) ----
    property bool writing: false
    property string lastError: ""
    property int _target: 0
    property int _attempts: 0

    readonly property bool onAc: Battery.onAc

    // Proyección para la fila del diseño 01: estado, editable, motivo,
    // etiqueta y estado del switch (S2/S3/S4/S6/S11).
    readonly property var projection: ChargeLimitLogic.project({
        supported: root.supported,
        readFailed: root.readFailed,
        value: root.value,
        mechanism: root.mechanism,
        onAc: Battery.onAc,
        writing: root.writing
    })

    // Re-lectura del estado real: reset ANTES de lanzar (igual que
    // Hardware.refreshProcs); si el script no emite nada, queda "sin control".
    function refresh() {
        root.supported = false;
        root.mechanism = "";
        root.path = "";
        root.bat = "";
        root.tlpKey = "";
        root.value = -1;
        root.readFailed = false;
        _readProc.exec(["sh", "-c", root._readScript, "selene-charge", root.config]);
    }

    // Cambia el tope según el mecanismo real (S11): percent activa el tope
    // porcentual (o 100 = sin tope); conservation escribe el booleano 1/0.
    // El objetivo se confirma por relectura, nunca en optimista.
    function apply(enabled) {
        if (!root.editable) return;
        const conservation = root.mechanism === "conservation";
        const target = conservation
            ? (enabled ? 1 : 0)
            : (enabled ? root.limit : 100);
        const plan = ChargeLimitLogic.writeArgs(root.mechanism, root.tlpKey, target);
        if (!plan.ok) {
            root.lastError = plan.error;
            root.refresh();
            return;
        }
        const result = Commands.argv(root._pkexec, plan.args);
        if (!result.ok) {
            root.lastError = result.error;
            root.refresh();
            return;
        }
        root.lastError = "";
        root.writing = true;
        root._target = target;
        root._attempts = 0;
        // Detached: pkexec abre su diálogo de autenticación y no debe morir
        // con la shell. onResult solo cubre el fallo de lanzamiento (sonda);
        // el éxito real lo declara la relectura (S12).
        Commands.launchDetached(result, "Tope de carga", function(ok, message) {
            if (!ok) {
                root.writing = false;
                root.lastError = message;
                root.refresh();
            }
        });
        root.refresh();
    }

    readonly property bool editable:
        root.supported && !root.readFailed && root.value >= 0 && Battery.onAc && !root.writing

    // La línea llega ASÍNCRONA: acá es donde el valor ya es real y donde la
    // confirmación se puede resolver (S12). Comparar antes de esto compara
    // el reset a -1 y hace el éxito inalcanzable.
    function _applyReadLine(data) {
        // El script solo emite una línea con datos; las vacías se ignoran
        // para no confundirlas con "sin control" tras una emisión válida.
        if (typeof data !== "string" || data.trim() === "") return;
        const parsed = ChargeLimitLogic.parseReadLine(data);
        root.supported = parsed.supported;
        root.mechanism = parsed.mechanism;
        root.path = parsed.path;
        root.bat = parsed.bat;
        root.tlpKey = ChargeLimitLogic.tlpKeyFor(parsed.bat, parsed.path);
        root.value = parsed.value === null ? -1 : parsed.value;
        root.readFailed = parsed.readFailed;
        // Un éxito tardío —pkexec terminó después de que el timer declarara el
        // fallo— tiene que limpiar el error: si no, el mensaje de fallo
        // sobrevive al valor que ya es el correcto.
        if (root._target >= 0
                && ChargeLimitLogic.confirmState(true, root._target, parsed.value) === "confirmed") {
            root.writing = false;
            root.lastError = "";
        }
    }

    // Sonda de lectura (POSIX sh). Emite UNA línea
    //   "<ruta> <valor> <mecanismo> <batería>"
    // o "<ruta> - <mecanismo> <batería>" si el control existe pero no se
    // puede leer. El valor configurado llega como $1 (validado en
    // normalizeConfig); nada se interpola en el texto:
    //   1) ruta al control o al directorio (batería o driver)
    //   2) nombre de batería ("BAT0")
    //   3) nombre de mecanismo ("ideapad_acpi")
    //   4) autodetección (a): umbrales porcentuales bajo BAT*
    //   5) autodetección (b): conservation_mode del driver ideapad_acpi,
    //      con el id VPC* descubierto, no hardcodeado
    // La batería para la clave TLP sale de la ruta del control o, para el
    // booleano de IdeaPad (que no la lleva), del primer BAT* existente.
    readonly property string _readScript: [
        'cfg="$1"',
        'ps=/sys/class/power_supply',
        'drv=/sys/bus/platform/drivers/ideapad_acpi',
        'f=""',
        'mech=""',
        'bat=""',
        'if [ -n "$cfg" ]; then',
        '  case "$cfg" in',
        '    */*)',
        '      if [ -r "$cfg/charge_control_end_threshold" ]; then f="$cfg/charge_control_end_threshold"',
        '      elif [ -r "$cfg/conservation_mode" ]; then f="$cfg/conservation_mode"',
        '      elif [ -r "$cfg" ] && [ ! -d "$cfg" ]; then f="$cfg"',
        '      fi',
        '      ;;',
        '    ideapad_acpi)',
        '      for d in "$drv"/VPC*/; do',
        '        if [ -r "${d}conservation_mode" ]; then f="${d}conservation_mode"; break; fi',
        '      done',
        '      ;;',
        '    *)',
        '      if [ -r "$ps/$cfg/charge_control_end_threshold" ]; then f="$ps/$cfg/charge_control_end_threshold"',
        '      elif [ -r "$ps/$cfg/conservation_mode" ]; then f="$ps/$cfg/conservation_mode"',
        '      fi',
        '      ;;',
        '  esac',
        'fi',
        // Autodetección: sólo cuando no hay control configurado. Un
        // chargeControl explícito es autoritativo — si no resuelve, el estado
        // es "sin soporte" y no se escribe sobre otro control en silencio.
        'if [ -z "$cfg" ] && [ -z "$f" ]; then',
        '  for d in "$ps"/BAT*/; do',
        '    if [ -r "${d}charge_control_end_threshold" ]; then f="${d}charge_control_end_threshold"; break; fi',
        '  done',
        'fi',
        'if [ -z "$cfg" ] && [ -z "$f" ]; then',
        '  for d in "$drv"/VPC*/; do',
        '    if [ -r "${d}conservation_mode" ]; then f="${d}conservation_mode"; break; fi',
        '  done',
        'fi',
        'if [ -n "$f" ]; then',
        '  case "$f" in',
        '    "$ps"/BAT*/*) d=$(dirname "$f"); bat=$(basename "$d") ;;',
        '    "$drv"/*)',
        '      for b in "$ps"/BAT*/; do b=$(basename "$b"); case "$b" in BAT[0-9]*) bat="$b"; break ;; esac; done',
        '      ;;',
        '  esac',
        '  case "$f" in',
        '    *conservation_mode*) mech="conservation" ;;',
        '    *) mech="percent" ;;',
        '  esac',
        '  v=$(cat "$f" 2>/dev/null)',
        '  if [ -n "$v" ]; then echo "$f $v $mech $bat"; else echo "$f - $mech $bat"; fi',
        'fi'
    ].join("\n")

    property Process _readProc: Process {
        stdout: SplitParser {
            onRead: data => root._applyReadLine(data)
        }
    }

    // El valor vivo puede cambiar por eventos AC o reinicio de TLP: muestreo
    // liviano, como el de Hardware.
    Timer {
        interval: 15000
        running: true
        repeat: true
        onTriggered: root.refresh()
    }

    // Confirmación por relectura (S12): el timer NO compara — solo cuenta
    // intentos y lanza la relectura; el éxito se declara en _applyReadLine,
    // donde el valor leído ya es real. 20 intentos x 1,5 s cubren un diálogo
    // de pkexec razonable; si el objetivo nunca aparece, el fallo queda
    // dicho y el control vuelve al valor real (S6).
    Timer {
        interval: 1500
        repeat: true
        running: root.writing
        onTriggered: {
            root._attempts++;
            root.refresh();
            if (root._attempts >= 20 && root.writing) {
                root.writing = false;
                root.lastError =
                    "No se pudo confirmar el cambio (¿TLP instalado? ¿autenticación cancelada?)";
            }
        }
    }

    onConfigChanged: root.refresh()

    Component.onCompleted: root.refresh()
}
