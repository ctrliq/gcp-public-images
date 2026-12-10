#!/usr/bin/env python3
# Guards for the shared build files under daisy/: the per-version copies must
# not drift, and the removed SIG/Cloud Next mirror-region machinery must not
# creep back in (the design now uses fixed mirror URLs in the kickstarts).
#
# Run from daisy/linux_common: python3 -m pytest tests

import filecmp
import pathlib

import pytest

DAISY_DIR = pathlib.Path(__file__).resolve().parents[2]
ROCKY_VERSIONS = ('8', '9', '10')


@pytest.mark.parametrize('name',
                         ['build_installer.py', 'enterprise_linux.wf.json'])
@pytest.mark.parametrize('version', ROCKY_VERSIONS)
def test_per_version_copies_match_top_level(name, version):
  assert filecmp.cmp(DAISY_DIR / name, DAISY_DIR / 'rocky' / version / name,
                     shallow=False)


@pytest.mark.parametrize('name',
                         ['build_installer.py', 'enterprise_linux.wf.json'])
def test_shared_build_files_have_no_mirror_region_machinery(name):
  text = (DAISY_DIR / name).read_text()
  for absent in ('@SCN_MIRROR_REGION@', 'MIRROR_REGION', 'ciq-mirror-region'):
    assert absent not in text, absent
