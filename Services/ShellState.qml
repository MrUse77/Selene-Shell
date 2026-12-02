pragma Singleton

import QtQuick

// Estado global de Selene: overlays, DND, historial de notificaciones y
// badges. Ventana única de verdad para la barra, el IPC y los módulos.
Item {
    id: root

    // Calendario por barra
    property bool calendarOpen: false
    property string calendarScreen: ""

    // Historial de notificaciones por barra
    property bool historyOpen: false
    property string historyScreen: ""

    // Selector de dispositivo de audio por barra
    property bool audioPickerOpen: false
    property string audioPickerScreen: ""
    // Centro del número de volumen en coordenadas de pantalla: el popup se
    // centra ahí en vez de alinearse a un borde.
    property real audioPickerCenterX: 0

    // Consola de actualizaciones por barra
    property bool updatesConsoleOpen: false
    property string updatesConsoleScreen: ""
    property real updatesConsoleCenterX: 0

    // Popup de tope de carga por barra
    property bool chargeOpen: false
    property string chargeScreen: ""
    // Centro del widget de batería en coordenadas de pantalla: el popup se
    // centra ahí, igual que el selector de audio con su número de volumen.
    property real chargeCenterX: 0

    // Notificaciones
    property bool dnd: false
    property int unread: 0
    readonly property ListModel history: ListModel {}

    readonly property int historyCap: 20

    function toggleCalendar(screenName) {
        if (calendarOpen && calendarScreen === screenName) {
            calendarOpen = false;
        } else {
            calendarScreen = screenName;
            calendarOpen = true;
        }
    }

    function toggleHistory(screenName) {
        if (historyOpen && historyScreen === screenName) {
            historyOpen = false;
        } else {
            historyScreen = screenName;
            historyOpen = true;
        }
    }

    function toggleAudioPicker(screenName, centerX) {
        if (audioPickerOpen && audioPickerScreen === screenName) {
            audioPickerOpen = false;
        } else {
            audioPickerScreen = screenName;
            audioPickerCenterX = centerX ?? 0;
            audioPickerOpen = true;
        }
    }

    function toggleUpdatesConsole(screenName, centerX) {
        if (updatesConsoleOpen && updatesConsoleScreen === screenName) {
            updatesConsoleOpen = false;
        } else {
            updatesConsoleScreen = screenName;
            updatesConsoleCenterX = centerX ?? 0;
            updatesConsoleOpen = true;
        }
        return updatesConsoleOpen;
    }

    function toggleCharge(screenName, centerX) {
        if (chargeOpen && chargeScreen === screenName) {
            chargeOpen = false;
        } else {
            chargeScreen = screenName;
            chargeCenterX = centerX ?? 0;
            chargeOpen = true;
        }
    }

    function addHistory(appName, summary, body, urgency) {
        history.insert(0, {
            app: appName ?? "",
            summary: summary ?? "",
            body: body ?? "",
            urgency: urgency ?? 1,
            time: Qt.formatDateTime(new Date(), "HH:mm")
        });
        if (history.count > historyCap) history.remove(history.count - 1);
        unread++;
    }

    function clearHistory() {
        history.clear();
        unread = 0;
    }

    // Evaluación aritmética del launcher ("=..." — la comparte el IPC
    // para poder probarla y para binds de calculadora). Tolerante al
    // "=" inicial: con o sin él.
    function evalExpr(expr) {
        expr = String(expr ?? "").trim();
        if (expr.startsWith("=")) expr = expr.slice(1).trim();
        if (expr === "" || !/^[\d\s+\-*/().,%]+$/.test(expr) || !/\d/.test(expr))
            return "";
        try {
            const val = Function(`"use strict"; return (${expr})`)();
            return (typeof val === "number" && isFinite(val)) ? String(val) : "";
        } catch (e) {
            return "";
        }
    }
}
