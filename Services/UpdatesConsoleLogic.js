.pragma library

// Estado puro de la consola de actualizaciones (#37). El QML ejecuta el
// proceso; estas transiciones hacen comprobables la salida y el ciclo de vida.
function initialState() {
    return {
        status: "idle",
        output: "",
        exitCode: null,
        error: ""
    };
}

function copy(state) {
    return {
        status: state.status,
        output: state.output,
        exitCode: state.exitCode,
        error: state.error
    };
}

function begin(state) {
    const next = initialState();
    next.status = "running";
    return next;
}

function appendLine(state, line) {
    const next = copy(state);
    next.output += String(line == null ? "" : line) + "\n";
    return next;
}

function finish(state, code, cancelled) {
    const next = copy(state);
    next.status = cancelled ? "cancelled" : (code === 0 ? "success" : "failure");
    next.exitCode = cancelled ? null : code;
    next.error = "";
    return next;
}

function fail(state, message) {
    const next = copy(state);
    next.status = "failure";
    next.exitCode = null;
    next.error = String(message == null ? "" : message);
    return next;
}

// Cerrar limpia sólo lo que ya terminó. Un proceso en curso conserva su salida
// y, sobre todo, el resultado que llega con la consola cerrada se conserva: es
// un resultado que el usuario todavía no vio. Descartarlo en silencio era el
// defecto de #47, así que no hay flag que lo haga.
function close(state) {
    if (state.status === "running") return state;
    return initialState();
}

// Decides whether fresh output may pull the view down. Only when the user was
// already at the bottom: scrolling up during a run has to survive the next
// line, or live scrollback is unusable until the process ends (#48).
function followsOutput(contentY, viewHeight, contentHeight) {
    const view = Number(viewHeight) || 0;
    const content = Number(contentHeight) || 0;
    if (content <= view) return true;

    const position = Number(contentY) || 0;
    return position + view >= content - 1;
}

// Cancelar frena el proceso trackeado, y Quickshell sólo mata el hijo directo:
// un nieto sobrevive (medido con un probe, ver odd/tasks/console-elevation.md
// L2). Una corrida cancelada puede tener un paso privilegiado todavía vivo, así
// que el popup lo informa en vez de dar el trabajo por terminado (#46).
//
// No hay heurística de "eleva o no": un override puede elevar sin nombrar
// pkexec ni sudo (paru lo hace solo, y existen doas/run0/wrappers), y callarlo
// justo cuando la transacción de root sigue viva es el peor error posible. La
// redacción es neutra para no afirmar de más.
function cancellationCaveat(state) {
    if (state.status !== "cancelled") return "";

    return "The update may still be running in the background. Check with: "
        + "pgrep -af 'pacman|paru'";
}

function statusText(state) {
    switch (state.status) {
    case "running":
        return "Updating…";
    case "success":
        return "Update completed";
    case "failure":
        return state.error || ("Update failed (exit code " + state.exitCode + ")");
    case "cancelled":
        return "Update cancelled";
    default:
        return "Ready to update";
    }
}
