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

// Sin datos no hay aviso: un fallo de red no puede convertirse en "actualizá".
function isNewer(candidate, current) {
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
    return typeof release.html_url === "string" ? release.html_url : "";
}
