.pragma library

// Estado puro de la consola de actualizaciones (#37). El QML ejecuta el
// proceso; estas transiciones hacen comprobables la salida y el ciclo de vida.
function initialState() {
    return {
        status: "idle",
        output: "",
        exitCode: null,
        error: "",
        clearOnExit: false
    };
}

function copy(state) {
    return {
        status: state.status,
        output: state.output,
        exitCode: state.exitCode,
        error: state.error,
        clearOnExit: state.clearOnExit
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
    if (state.clearOnExit) return initialState();

    const next = copy(state);
    next.status = cancelled ? "cancelled" : (code === 0 ? "success" : "failure");
    next.exitCode = cancelled ? null : code;
    next.error = "";
    return next;
}

function fail(state, message) {
    if (state.clearOnExit) return initialState();

    const next = copy(state);
    next.status = "failure";
    next.exitCode = null;
    next.error = String(message == null ? "" : message);
    return next;
}

function close(state) {
    if (state.status !== "running") return initialState();
    const next = copy(state);
    next.clearOnExit = true;
    return next;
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
