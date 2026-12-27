"""Programs the packaged app starts (the distro's FFmpeg) must see the system's libraries, not the bundle's."""
from app import child_env


def test_restores_the_library_path_the_system_had_before_the_bundle():
    env = {"LD_LIBRARY_PATH": "/opt/clipforge/_internal", "LD_LIBRARY_PATH_ORIG": "/usr/local/lib"}
    child_env.restore_system_library_path(env, frozen=True, linux=True)
    assert env == {"LD_LIBRARY_PATH": "/usr/local/lib"}


def test_drops_the_bundle_path_when_the_system_had_none():
    env = {"LD_LIBRARY_PATH": "/opt/clipforge/_internal", "PATH": "/usr/bin"}
    child_env.restore_system_library_path(env, frozen=True, linux=True)
    assert env == {"PATH": "/usr/bin"}


def test_a_source_run_keeps_its_environment():
    env = {"LD_LIBRARY_PATH": "/home/me/lib"}
    child_env.restore_system_library_path(env, frozen=False, linux=True)
    assert env == {"LD_LIBRARY_PATH": "/home/me/lib"}


def test_windows_is_untouched():
    env = {"LD_LIBRARY_PATH": "x", "LD_LIBRARY_PATH_ORIG": "y"}
    child_env.restore_system_library_path(env, frozen=True, linux=False)
    assert env == {"LD_LIBRARY_PATH": "x", "LD_LIBRARY_PATH_ORIG": "y"}
