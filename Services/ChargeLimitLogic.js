// Proyección pura del tope de carga (TLP). Este archivo no importa Qt ni nada
// del shell: la suite en tests/charge-limit/ lo ejercita sin levantar la
// shell (S9). Implementa los dos mecanismos que existen de verdad (S11):
//   percent      → umbrales porcentuales (charge_control_end_threshold, 20..100)
//   conservation → booleano legacy de IdeaPad (conservation_mode de
//                  ideapad_acpi, escribe 1/0, nunca un porcentaje)
// La escritura nunca toca sysfs: viaja por el camino privilegiado de
// Services/Commands.qml (S5) como drop-in de TLP con rollback (S7).

// Ruta del conf declarado (S7): un drop-in de TLP, persistente con rollback.
const CONF_PATH = "/etc/tlp.d/50-selene-charge.conf";
// Los dos puntos viajan: los ids de dispositivos (VPC2004:00 de IdeaPad) los
// llevan, y son inofensivos para sh al ir como argumento separado.
const SAFE_CONFIG_PATTERN = /^[A-Za-z0-9/_.:-]+$/;

// Tope de conservación porcentual por defecto (solo tiene sentido para el
// mecanismo percent; el booleano de IdeaPad no lleva número).
const DEFAULT_LIMIT = 80;

// El setting declarativo acepta tres formas, igual que tempSensor (S8):
//   ruta al control o al directorio de la batería / del driver
//   nombre de batería ("BAT0")
//   nombre de mecanismo ("ideapad_acpi")
// Cualquier otra cosa cae a autodetección ("").
function normalizeConfig(raw) {
    if (typeof raw !== "string") return "";
    const trimmed = raw.trim();
    return SAFE_CONFIG_PATTERN.test(trimmed) ? trimmed : "";
}

// Tope porcentual configurable por env neutra (SHELL_CHARGE_LIMIT);
// entero 20..99 o el default. 100 significa "sin tope".
function isValidLimit(value) {
    return typeof value === "number" && Number.isInteger(value) && value >= 20 && value <= 99;
}

function limitFromEnv(raw, fallback) {
    if (typeof raw !== "string") return fallback;
    const parsed = Number(raw.trim());
    return isValidLimit(parsed) ? parsed : (fallback ?? DEFAULT_LIMIT);
}

// El mecanismo lo determina el control detectado, no al revés.
function mechanismFor(path) {
    return typeof path === "string" && path.indexOf("conservation_mode") !== -1
        ? "conservation" : "percent";
}

// Una línea del script de lectura, con cuatro campos:
//   "<ruta> <valor> <mecanismo> <batería>"
//   "<ruta> - <mecanismo> <batería>"  → control presente, lectura fallida (S4)
//   nada                              → sin control detectado (válido, S8)
// El valor se valida según el mecanismo: percent 0..100, conservation 0/1.
function parseReadLine(line) {
    const none = function() {
        return { supported: false, path: "", value: null, readFailed: false,
                 mechanism: "", bat: "" };
    };
    const text = typeof line === "string" ? line.trim() : "";
    if (text === "") return none();
    const fields = text.split(/\s+/);
    if (fields.length !== 4) return none();
    const path = fields[0];
    const valueText = fields[1];
    const mechanism = fields[2];
    const bat = fields[3];
    if (mechanism !== "percent" && mechanism !== "conservation") return none();
    const unreadable = function() {
        return { supported: true, path: path, value: null, readFailed: true,
                 mechanism: mechanism, bat: bat };
    };
    if (valueText === "-") return unreadable();
    const value = Number(valueText);
    if (!Number.isInteger(value)) return unreadable();
    if (mechanism === "conservation" && value !== 0 && value !== 1) return unreadable();
    if (mechanism === "percent" && (value < 0 || value > 100)) return unreadable();
    return { supported: true, path: path, value: value, readFailed: false,
             mechanism: mechanism, bat: bat };
}

// Clave TLP (S11): primero el nombre de la batería descubierto por la sonda
// (el booleano de IdeaPad no lo lleva en la ruta); si no, se busca en la ruta
// del control; sin nada identificable, la clave global de TLP.
function tlpKeyFor(bat, path) {
    const fromName = /(BAT[0-9]+)/.exec(typeof bat === "string" ? bat : "");
    if (fromName) return "STOP_CHARGE_THRESH_" + fromName[1];
    const fromPath = /(BAT[0-9]+)/.exec(typeof path === "string" ? path : "");
    if (fromPath) return "STOP_CHARGE_THRESH_" + fromPath[1];
    return "STOP_CHARGE_THRESH";
}

// S12: la comparación ocurre cuando llega la lectura, no después de lanzarla.
// Sin escritura en curso no hay confirmación que evaluar (null); una lectura
// sin valor o que no matchea el objetivo sigue pendiente; el match confirma.
function confirmState(writing, target, value) {
    if (writing !== true) return null;
    if (typeof value !== "number") return "pending";
    return value === target ? "confirmed" : "pending";
}

// Script de escritura (POSIX sh). Argumentos: $1 = clave TLP, $2 = valor,
// $3 = ruta del conf. Antes de escribir respalda el conf previo en .bak (S7);
// si `tlp start` falla, restaura el estado anterior y sale con error, así que
// el sistema nunca queda a mitad de camino. La .bak conservada también es la
// forma manual de volver al valor anterior.
function writeScript() {
    return [
        'conf="$3"',
        'bak="$conf.bak"',
        'tmp="$conf.selene-tmp"',
        'if [ -f "$conf" ]; then',
        // Un .bak vacío mentiría sobre el estado anterior: si el respaldo
        // falla, no se deja un archivo a medias.
        '  cp -a "$conf" "$bak" || { rm -f "$bak"; exit 4; }',
        'fi',
        // Escritura atómica: escribir directo al conf lo trunca antes de saber
        // si el contenido entró, así que un fallo dejaba el drop-in a medias con
        // el respaldo intacto pero sin restaurar. Con temporal + mv no hay
        // ventana en la que el conf exista a medio escribir.
        "printf '%s=%s\\n' \"$1\" \"$2\" > \"$tmp\" || { rm -f \"$tmp\"; exit 5; }",
        'mv -f "$tmp" "$conf" || { rm -f "$tmp"; exit 6; }',
        'tlp start >/dev/null 2>&1 || {',
        '  if [ -f "$bak" ]; then mv "$bak" "$conf"; else rm -f "$conf"; fi',
        '  tlp start >/dev/null 2>&1',
        '  exit 7',
        '}',
        'exit 0'
    ].join("\n");
}

// Plan de escritura (S5): los argumentos extra para Commands.argv() sobre el
// comando pkexec resuelto. El script viaja como constante (nada se interpola);
// la clave y el valor entran como argumentos ya validados acá, según
// mecanismo: percent escribe 20..100 (100 = sin tope), conservation 1/0.
function writeArgs(mechanism, key, value) {
    const fail = function(error) {
        return { ok: false, args: [], error: error };
    };
    if (typeof key !== "string" || !/^[A-Z0-9_]+$/.test(key))
        return fail("Clave TLP inválida");
    if (mechanism === "conservation") {
        if (value !== 0 && value !== 1)
            return fail("El modo conservación es un booleano, no un porcentaje");
    } else if (mechanism === "percent") {
        if (!isValidLimit(value) && value !== 100)
            return fail("Tope fuera de rango (20..100)");
    } else {
        return fail("Mecanismo desconocido");
    }
    return {
        ok: true,
        args: ["sh", "-c", writeScript(), "selene-charge-write", key, String(value), CONF_PATH],
        error: ""
    };
}

// Estado del switch según mecanismo: el booleano de IdeaPad se enciende con 1;
// el umbral porcentual, con cualquier valor por debajo de 100.
function checkedFor(mechanism, value) {
    return mechanism === "conservation" ? value === 1 : value < 100;
}

// Proyección de la fila del diseño 01: los estados son los cuatro del diseño
// más "confirming". `checked` null significa "no hay switch que mostrar" (S2:
// nunca un switch inerte ni un botón muerto).
//   unsupported  → bloque de texto, sin switch
//   unreadable   → bloque de texto (S4: no se muestra el último valor como actual)
//   noAc         → fila con switch inerte y el motivo junto al control (S3)
//   confirming   → fila con switch inerte mientras la relectura confirma (S4/S12)
//   ready        → fila con switch activo (S6: el fallo se muestra aparte)
function project(state) {
    if (state.supported !== true)
        return {
            state: "unsupported", editable: false, checked: null,
            reason: "", sub: "Este hardware no expone control de carga"
        };

    const value = (typeof state.value === "number" && Number.isFinite(state.value))
        ? state.value : null;
    if (state.readFailed === true || value === null)
        return {
            state: "unreadable", editable: false, checked: null,
            reason: "No se pudo leer el tope actual", sub: "No se pudo leer el tope actual"
        };

    const conservation = state.mechanism === "conservation";
    const checked = checkedFor(state.mechanism, value);
    const subConservacion = conservation
        ? "Conservación de IdeaPad"
        : "Conservación · tope " + value + "%";
    const subSinTope = conservation
        ? "Sin conservación · carga completa"
        : "Sin tope · carga completa";

    if (state.writing === true)
        return {
            state: "confirming", editable: false, checked: checked,
            reason: "Aplicando…", sub: "Aplicando el cambio…"
        };

    if (state.onAc !== true)
        return {
            state: "noAc", editable: false, checked: checked,
            reason: "Conectá el cargador para cambiarlo",
            sub: (checked ? subConservacion : subSinTope) + " · conectá el cargador para cambiarlo"
        };

    return {
        state: "ready", editable: true, checked: checked, reason: "",
        sub: checked ? subConservacion : subSinTope
    };
}
