"""tools/cdd_fetch.py, Spain: the name rule, the lists (a JNLP's request, an import), adopt, diff, plan, fetch and
check, against a fake CNIG of its own (the list's address and the file server). No test reaches CNIG: the module's
addresses are replaced by a dead one before every test, and the fake's by its own."""

import pytest

from test_cdd_fetch import cf


# the name rule

@pytest.mark.parametrize("name, product, zone, sheet, release", [
    ("MDT50CM-ETRS89-H29-0526-6-8-COB3-V1.tif", "mdt50", 29, "0526-6-8", 1),
    ("MDT50CM_REGCAN95_H28_1079-2-1-1-COB3-V1.tif", "mdt50", 28, "1079-2-1-1", 1),
    ("MDT50CM_REGCAN95_H28_1084-1_2-Bis-1-1-COB3-V1.tif", "mdt50", 28, "1084-1-2-BIS-1-1", 1),
    ("MDS50CM-ETRS89-H30_0458-2-8-COB3-V1.tif", "mds50", 30, "0458-2-8", 1),
    ("MDS50CM-REGCAN95-H28-1088-3_4-3-2-COB3-V1.tif", "mds50", 28, "1088-3-4-3-2", 1),
    ("MDS50CM-ETRS89-H29-0775B-8-5-COB3-V1.tif", "mds50", 29, "0775B-8-5", 1),
    ("MDT02-ETRS89-HU30-0914C-1-COB2.tif", "mdt02", 30, "0914C-1", None),
    ("MDT02_ETRS89_HU29_1033-1_extendida-COB2.tif", "mdt02", 29, "1033-1-EXTENDIDA", None),
    ("MDT02-ETRS89-HU30-1078-2_C-COB2.tif", "mdt02", 30, "1078-2-C", None),
    ("MDT02-REGCAN95-HU28-1096-3-4-COB2.tif", "mdt02", 28, "1096-3-4", None),
    ("MDS02_ETRS89_H30_PM-2_1053-4.tif", "mds02", 30, "1053-4", None),
    ("MDS02_REGCAN95_H28_PM-2_1084-1-2.tif", "mds02", 28, "1084-1-2", None),
    ("MDT02-WGS84-0961-3-COB2.tif", "mdt02", None, "0961-3", None),
    ("MDS02_WGS84_PM-2_0958-3.TIF", "mds02", None, "0958-3", None),
])
def test_the_name_rule_reads_cnigs_spellings(name, product, zone, sheet, release):
    found = cf.spain_name(name)
    assert (found["product"], found["zone"], found["sheet"], found["release"]) == (product, zone, sheet, release)
    assert found["collection"] == (None if zone is None else "%s-h%d" % (product, zone))
    assert found["folder"] == sheet[:3]
    assert cf.spain_name(name.upper()) == cf.spain_name(name.lower()) == found  # either case, the extension's too


def test_the_sheet_key_ignores_separators_and_case():
    v1 = cf.spain_name("MDT50CM_REGCAN95_H28_1084-1_2-Bis-1-1-COB3-V1.tif")
    for v2 in ("MDT50CM_REGCAN95_H28_1084-1_2-Bis-1-1-COB3-V2.tif", "mdt50cm-regcan95-h28-1084_1-2_BIS_1_1_cob3_v2.tif",
               "MDT50CM-REGCAN95-H28-1084-1-2-Bis-1-1-V2-COB3.tif"):
        found = cf.spain_name(v2)
        assert (found["product"], found["zone"], found["sheet"], found["release"]) == ("mdt50", 28, v1["sheet"], 2)


@pytest.mark.parametrize("name", [
    "MDT50CM-ETRS89-H29-0526-6-8-COB3-V1.zip",   # not a .tif
    "MDT05-ETRS89-HU30-0914-1-COB2.tif",          # another product
    "MDT50CM-ETRS89-H27-0526-6-8-COB3-V1.tif",   # a zone outside 28 to 31
    "MDT50CM-ETRS89-0526-6-8-COB3-V1.tif",       # no zone and not WGS84
    "MDT50CM-ED50-H30-0526-6-8-COB3-V1.tif",     # another datum
    "MDT50CM-ETRS89-H30-COB3-V1.tif",            # no sheet
    "MDT50CM-ETRS89-H30-52-6-8-COB3-V1.tif",     # a sheet number of two digits
    "MDT50CM-ETRS89-H30-0526-6-8-COB3-V1-V2.tif",  # two releases
    "MDT50CM-ETRS89-H30-0526-6-.tif",            # an empty part
    "../MDT50CM-ETRS89-H30-0526-6-8-COB3-V1.tif/x",
])
def test_a_name_the_rule_cannot_read_is_none(name):
    assert cf.spain_name(name) is None


def test_the_version_is_cnigs_id_and_the_size_text():
    entry = {"cnig_id": "123456", "size_text": "12.34"}
    assert cf.spain_version(entry) == "123456:12.34"
    assert cf.spain_version({"cnig_id": "123456", "size_text": "12,34"}) == "123456:12.34"  # a decimal comma
