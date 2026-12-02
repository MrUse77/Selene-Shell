import QtQuick
import QtTest
import "../../Services/UpdatesConsoleLogic.js" as UpdatesConsoleLogic

TestCase {
    id: root
    name: "UpdatesConsoleLogic"

    function test_begin_resets_previous_output_and_result() {
        let state = UpdatesConsoleLogic.initialState();
        state = UpdatesConsoleLogic.appendLine(state, "old output");
        state = UpdatesConsoleLogic.finish(state, 1, false);

        const started = UpdatesConsoleLogic.begin(state);

        compare(started.status, "running");
        compare(started.output, "");
        compare(started.exitCode, null);
        compare(started.error, "");
    }

    function test_output_lines_are_appended_in_arrival_order() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.appendLine(state, "stdout line");
        state = UpdatesConsoleLogic.appendLine(state, "stderr line");

        compare(state.output, "stdout line\nstderr line\n");
    }

    function test_finish_distinguishes_success_from_an_exit_code_failure() {
        const running = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        const succeeded = UpdatesConsoleLogic.finish(running, 0, false);
        const failed = UpdatesConsoleLogic.finish(running, 23, false);

        compare(succeeded.status, "success");
        compare(succeeded.exitCode, 0);
        compare(UpdatesConsoleLogic.statusText(succeeded), "Update completed");
        compare(failed.status, "failure");
        compare(failed.exitCode, 23);
        compare(UpdatesConsoleLogic.statusText(failed), "Update failed (exit code 23)");
    }

    function test_start_or_parse_failure_is_visible() {
        const running = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        const failed = UpdatesConsoleLogic.fail(running, "Unable to start missing-paru");

        compare(failed.status, "failure");
        compare(failed.error, "Unable to start missing-paru");
        compare(UpdatesConsoleLogic.statusText(failed), "Unable to start missing-paru");
    }

    function test_cancellation_has_its_own_final_state() {
        const running = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        const cancelled = UpdatesConsoleLogic.finish(running, null, true);

        compare(cancelled.status, "cancelled");
        compare(cancelled.exitCode, null);
        compare(UpdatesConsoleLogic.statusText(cancelled), "Update cancelled");
    }

    function test_close_clears_an_idle_result_immediately() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.appendLine(state, "done");
        state = UpdatesConsoleLogic.finish(state, 0, false);

        const closed = UpdatesConsoleLogic.close(state);

        compare(closed.status, "idle");
        compare(closed.output, "");
        compare(closed.exitCode, null);
    }

    function test_close_while_running_keeps_the_output_for_the_reopen() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.appendLine(state, "resolving dependencies");
        state = UpdatesConsoleLogic.close(state);

        compare(state.status, "running");
        compare(state.output, "resolving dependencies\n");

        state = UpdatesConsoleLogic.appendLine(state, "downloading packages");
        compare(state.output, "resolving dependencies\ndownloading packages\n");
    }

    function test_close_then_exit_keeps_the_late_result() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.appendLine(state, "resolving dependencies");
        state = UpdatesConsoleLogic.close(state);

        const finished = UpdatesConsoleLogic.finish(state, 0, false);

        compare(finished.status, "success", "un resultado que el usuario no vio no se descarta");
        compare(finished.exitCode, 0);
        compare(finished.output, "resolving dependencies\n");
        compare(UpdatesConsoleLogic.statusText(finished), "Update completed");
    }

    function test_close_then_failure_keeps_the_exit_code() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.close(state);

        const failed = UpdatesConsoleLogic.finish(state, 23, false);

        compare(failed.status, "failure");
        compare(failed.exitCode, 23);
        compare(UpdatesConsoleLogic.statusText(failed), "Update failed (exit code 23)");
    }

    function test_close_then_cancel_reports_cancelled() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.appendLine(state, "downloading");
        state = UpdatesConsoleLogic.close(state);

        const cancelled = UpdatesConsoleLogic.finish(state, null, true);

        compare(cancelled.status, "cancelled");
        compare(UpdatesConsoleLogic.statusText(cancelled), "Update cancelled");
    }

    function test_close_clears_a_result_the_user_already_saw() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.close(state);
        state = UpdatesConsoleLogic.finish(state, 0, false);

        const closed = UpdatesConsoleLogic.close(state);

        compare(closed.status, "idle");
        compare(closed.output, "");
        compare(closed.exitCode, null);
    }

    function test_cancellation_caveat_only_after_a_cancelled_run() {
        const running = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        compare(UpdatesConsoleLogic.cancellationCaveat(running), "",
                "mientras corre todavia no hay nada que advertir");

        const cancelled = UpdatesConsoleLogic.finish(running, null, true);
        verify(UpdatesConsoleLogic.cancellationCaveat(cancelled).indexOf("pgrep") !== -1,
               "el aviso tiene que nombrar un comando ejecutable");

        compare(UpdatesConsoleLogic.cancellationCaveat(
                    UpdatesConsoleLogic.finish(running, 0, false)), "",
                "un exito no deja transaccion viva");
        compare(UpdatesConsoleLogic.cancellationCaveat(
                    UpdatesConsoleLogic.finish(running, 1, false)), "",
                "un fallo tampoco");
        compare(UpdatesConsoleLogic.cancellationCaveat(UpdatesConsoleLogic.initialState()), "");
    }

    function test_auto_follow_only_when_the_view_is_already_at_the_bottom() {
        verify(UpdatesConsoleLogic.followsOutput(900, 100, 1000), "en el fondo sigue");
        verify(UpdatesConsoleLogic.followsOutput(899, 100, 1000), "un pixel arriba sigue contando");
        verify(!UpdatesConsoleLogic.followsOutput(300, 100, 1000), "scrolleado arriba no se mueve");
        verify(UpdatesConsoleLogic.followsOutput(0, 100, 40), "contenido mas corto que la vista");
    }
}
