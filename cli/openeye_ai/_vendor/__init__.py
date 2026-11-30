"""Backend packages bundled into the wheel (see [tool.hatch...force-include] in
pyproject.toml): ``governance`` and ``perception.models`` from backend/src, so
``openeye govern`` works from a pip/uvx install, not only a repo checkout.
Never imported as ``openeye_ai._vendor.*``; openeye_ai._backend_path puts this
directory on sys.path instead, because the bundled code uses absolute imports."""
