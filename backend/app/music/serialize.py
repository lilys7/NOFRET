"""versioned json serialization for tab arrangements."""

from app.music.tab import TAB_SCHEMA_VERSION, TabArrangement

SUPPORTED_TAB_VERSIONS = {"0.1.0", "0.2.0", "0.3.0"}


class UnsupportedTabVersionError(ValueError):
    pass


def dump_arrangement(arrangement: TabArrangement) -> str:
    return arrangement.model_dump_json()


def load_arrangement(payload: str) -> TabArrangement:
    arrangement = TabArrangement.model_validate_json(payload)
    if arrangement.schema_version not in SUPPORTED_TAB_VERSIONS:
        raise UnsupportedTabVersionError(
            f"unsupported tab schema {arrangement.schema_version}; "
            f"this build writes {TAB_SCHEMA_VERSION}"
        )
    return arrangement
