"""Read-only view of a Controller task. The panel owns no workflow state."""


def read_status(controller, run):
    view = controller.query(run)
    return {key: view[key] for key in (
        "run_id", "input_version", "outcome", "remaining", "reason", "wait_id", "report_id"
    ) if key in view}
