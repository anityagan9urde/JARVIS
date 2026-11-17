"""Every health check, one file each. Adding a check means adding a file and listing it here."""
from . import air, asleep, drowsy, eyestrain, fall, posture, rhythm, sitting, stress, vitals

ALL = (asleep, fall, sitting, posture, eyestrain, drowsy, stress, air, rhythm, vitals)


def default_checks() -> list:
    return [module.Check() for module in ALL]
