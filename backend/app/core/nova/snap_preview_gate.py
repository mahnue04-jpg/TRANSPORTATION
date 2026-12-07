"""Local/CI-only gate for the initial Snap integration checkpoint."""
import os


def snap_test_preview_enabled() -> bool:
    """Require two explicit test flags; never enable on a hosted Render service."""
    return (
        os.getenv("TESTING", "").strip().lower() == "true"
        and os.getenv("NOVA_SNAP_TEST_PREVIEW", "").strip() == "1"
        and not os.getenv("RENDER", "").strip()
        and not os.getenv("RENDER_SERVICE_ID", "").strip()
    )
