.pragma library

// Versión de Selene: parseo y comparación. Puro, sin Quickshell ni red, para
// que la decisión de "hay una versión más nueva" sea ejecutable y testeable.

// "v0.1.0", "0.1.0" y "0.1.0-rc1" son la misma terna; el sufijo se ignora a
// propósito: un pre-release no habilita un aviso de actualización.
function parse(text) {
    if (typeof text !== "string") return null;
    const match = /^\s*v?(\d+)\.(\d+)\.(\d+)/.exec(text);
    if (!match) return null;
    return { major: Number(match[1]), minor: Number(match[2]), patch: Number(match[3]) };
}

// Positivo si `a` es más nueva que `b`, 0 si son iguales, negativo si es más
// vieja, null si alguna de las dos no parsea (no se puede afirmar nada).
function compare(a, b) {
    const pa = parse(a);
    const pb = parse(b);
    if (!pa || !pb) return null;
    const left = [pa.major, pa.minor, pa.patch];
    const right = [pb.major, pb.minor, pb.patch];
    for (let i = 0; i < 3; i++) {
        if (left[i] !== right[i]) return left[i] - right[i];
    }
    return 0;
}

// Interpreta un flag textual del entorno: `0/false/no/off` apagan,
// `1/true/yes/on` prenden, y cualquier otra cosa deja el fallback (#45).
function envFlag(raw, fallback) {
    if (raw === undefined || raw === null || raw === "") return fallback;

    const text = String(raw).trim().toLowerCase();
    if (["0", "false", "no", "off"].indexOf(text) !== -1) return false;
    if (["1", "true", "yes", "on"].indexOf(text) !== -1) return true;
    return fallback;
}

// Este es el único repositorio cuyos releases se ofrecen. El prefijo fija
// esquema y host, así que un upstream comprometido o un tag mal puesto no puede
// llevarse el navegador a otro lado presentándolo como la descarga (#44).
const RELEASE_URL_PREFIX = "https://github.com/MrUse77/Selene-Shell/releases/";

function isTrustedReleaseUrl(url) {
    if (typeof url !== "string") return false;
    if (!url.startsWith(RELEASE_URL_PREFIX)) return false;
    return url.length > RELEASE_URL_PREFIX.length;
}

// Un tag con sufijo (`v0.2.0-rc1`) es un pre-release y nunca se ofrece como
// actualización, ni siquiera cuando la terna es mayor: `parse` compara ternas e
// ignora el sufijo a propósito, así que la decisión va acá (#44).
function isPrerelease(text) {
    if (typeof text !== "string") return false;
    return /^\s*v?\d+\.\d+\.\d+-/.test(text);
}

// Sin datos no hay aviso: un fallo de red no puede convertirse en "actualizá".
function isNewer(candidate, current) {
    if (isPrerelease(candidate)) return false;
    const delta = compare(candidate, current);
    return delta === null ? false : delta > 0;
}

// `tag_name` de api.github.com/repos/<owner>/<repo>/releases/latest.
function tagFromRelease(release) {
    if (!release || typeof release !== "object") return "";
    return typeof release.tag_name === "string" ? release.tag_name : "";
}

function urlFromRelease(release) {
    if (!release || typeof release !== "object") return "";
    const url = typeof release.html_url === "string" ? release.html_url : "";
    return isTrustedReleaseUrl(url) ? url : "";
}
