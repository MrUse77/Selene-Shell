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
        compare(started.clearOnExit, false);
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
        compare(closed.clearOnExit, false);
    }

    function test_close_while_running_preserves_output_only_until_exit() {
        let state = UpdatesConsoleLogic.begin(UpdatesConsoleLogic.initialState());
        state = UpdatesConsoleLogic.appendLine(state, "resolving dependencies");
        state = UpdatesConsoleLogic.close(state);

        compare(state.status, "running");
        compare(state.output, "resolving dependencies\n");
        compare(state.clearOnExit, true);

        state = UpdatesConsoleLogic.appendLine(state, "downloading packages");
        compare(state.output, "resolving dependencies\ndownloading packages\n");

        const finished = UpdatesConsoleLogic.finish(state, 0, false);
        compare(finished.status, "idle");
        compare(finished.output, "");
        compare(finished.exitCode, null);
        compare(finished.clearOnExit, false);
    }
}
