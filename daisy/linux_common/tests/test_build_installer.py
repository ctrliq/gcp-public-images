#!/usr/bin/env python3
# Guards for the shared build files under daisy/: the per-version copies must
# not drift, and the removed SIG/Cloud Next mirror-region machinery must not
# creep back in (the design now uses fixed mirror URLs in the kickstarts).
#
# Run from daisy/linux_common: python3 -m pytest tests

import filecmp
import pathlib
import sys

import pytest

DAISY_DIR = pathlib.Path(__file__).resolve().parents[2]
ROCKY_VERSIONS = ('8', '9', '10')

sys.path.insert(0, str(DAISY_DIR))
import build_installer  # noqa: E402


def test_wait_for_disk_link_retries_until_udev_creates_link(monkeypatch):
  calls = []

  def fake_readlink(path):
    calls.append(path)
    if len(calls) < 3:
      raise FileNotFoundError(2, 'No such file or directory', path)
    return '/dev/nvme0n2p1'

  monkeypatch.setattr(build_installer.os, 'readlink', fake_readlink)
  monkeypatch.setattr(build_installer.time, 'sleep', lambda secs: None)

  assert build_installer.WaitForDiskLink(
      '/dev/disk/by-id/google-disk-installer-part1') == '/dev/nvme0n2p1'
  assert len(calls) == 3


def test_wait_for_disk_link_raises_after_exhausting_attempts(monkeypatch):
  def fake_readlink(path):
    raise FileNotFoundError(2, 'No such file or directory', path)

  monkeypatch.setattr(build_installer.os, 'readlink', fake_readlink)
  monkeypatch.setattr(build_installer.time, 'sleep', lambda secs: None)

  with pytest.raises(FileNotFoundError):
    build_installer.WaitForDiskLink(
        '/dev/disk/by-id/google-disk-installer-part1', attempts=3)


def test_build_installer_resolves_disks_via_wait_for_disk_link():
  src = (DAISY_DIR / 'build_installer.py').read_text()
  assert 'WaitForDiskLink(' in src
  assert "os.readlink('/dev/disk/by-id/google-disk-installer" not in src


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
