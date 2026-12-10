#!/usr/bin/env python3
# Guards for the SCN kickstarts (Rocky 8/9/10 optimized GCE images): SIG/Cloud
# Next must come from CIQ's own mirrors and never from depot.ciq.com. The main
# SCN 8/9 repos install and update from the regional GCP mirrors; everything
# the GCP mirrors do not carry (nonfree, testing, debug, source, and all of
# SCN 10) uses the CIQ Azure mirrors.
#
# Run from daisy/linux_common: python3 -m pytest tests

import configparser
import pathlib
import re
import shutil
import subprocess

import pytest

DAISY_DIR = pathlib.Path(__file__).resolve().parents[2]
ROCKY_DIR = DAISY_DIR / 'rocky'
FIXTURES = pathlib.Path(__file__).resolve().parent / 'fixtures'
GCP_MIRROR = 'https://rocky-linux-us-central1.production.gcp.mirrors.ctrliq.cloud'
AZURE_EASTUS = 'https://depot.eastus.prod.azure.ciq.com'
AZURE_SOUTHEASTASIA = 'https://depot.southeastasia.prod.azure.ciq.com'
VAR_PRINTF_RE = re.compile(
    r"^printf '%s\\n' '(?P<url>[^']+)' > /etc/dnf/vars/(?P<var>scnbaseurl[12])$",
    re.MULTILINE)

SCN_KICKSTARTS = sorted(
    p for v in ('8', '9')
    for p in (ROCKY_DIR / v / 'kickstart').glob('*optimized_gcp*.cfg'))
SCN10_KICKSTARTS = sorted(
    (ROCKY_DIR / '10' / 'kickstart').glob('*optimized_gcp*.cfg'))
ALL_SCN_KICKSTARTS = SCN_KICKSTARTS + SCN10_KICKSTARTS


def _target(path):
  version = path.parent.parent.name
  arch = 'aarch64' if 'arm64' in path.name else 'x86_64'
  return version, arch


def _ids(paths):
  return [p.name for p in paths]


def _fixture_vars(version):
  return FIXTURES / ('el10/dnf-vars' if version == '10' else 'dnf-vars-el9')


def _var_printf_lines(ks_text):
  matches = list(VAR_PRINTF_RE.finditer(ks_text))
  found = {m.group('var'): m.group('url') for m in matches}
  assert found == {
      'scnbaseurl1': AZURE_EASTUS,
      'scnbaseurl2': AZURE_SOUTHEASTASIA,
  }, 'expected the scn baseurl vars to be set to the Azure mirrors'
  return [m.group(0) for m in matches]


def _expand_vars(text, values):
  for name, value in values.items():
    text = text.replace('$' + name, value)
  return text


def test_all_scn_8_and_9_kickstarts_are_covered():
  assert len(SCN_KICKSTARTS) == 12


def test_all_scn_10_kickstarts_are_covered():
  assert len(SCN10_KICKSTARTS) == 7


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_no_kickstart_references_depot(ks):
  assert 'depot.ciq.com' not in ks.read_text()


@pytest.mark.parametrize('ks', SCN_KICKSTARTS, ids=_ids(SCN_KICKSTARTS))
def test_install_tree_uses_the_gcp_mirror(ks):
  version, arch = _target(ks)
  url_lines = [l for l in ks.read_text().splitlines() if l.startswith('url ')]

  assert url_lines == [
      'url --url="%s/pub/sigcloud-next%s-%s/"' %
      (GCP_MIRROR, version, arch)
  ]


@pytest.mark.parametrize('ks', SCN10_KICKSTARTS, ids=_ids(SCN10_KICKSTARTS))
def test_scn10_install_tree_uses_azure_mirror(ks):
  _, arch = _target(ks)
  url_lines = [l for l in ks.read_text().splitlines() if l.startswith('url ')]

  assert url_lines == [
      'url --url="%s/public/files/ciq-scn-10/ciq-scn-10.%s"' %
      (AZURE_EASTUS, arch)
  ]


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_no_mirror_region_machinery_remains(ks):
  text = ks.read_text()

  for absent in ('ciq-mirror-region', '@SCN_MIRROR_REGION@', 'MIRROR_REGION',
                 'ciqmirrorregion'):
    assert absent not in text, absent


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_nonfree_repo_uses_azure_mirror(ks):
  version, arch = _target(ks)
  text = ks.read_text()
  nonfree = [l for l in text.splitlines() if 'nonfree' in l and
             l.startswith('repo ')]

  if 'accelerator' not in ks.name:
    assert nonfree == []
    return
  if version in ('8', '9'):
    expected = ('repo --name=ciq-sigcloud-next-nonfree-{v} --baseurl='
                '"{a}/public/files/ciq-sigcloud-next-{v}/ciq-sigcloud-next'
                '-{v}-nonfree.{arch}"').format(
                    v=version, a=AZURE_EASTUS, arch=arch)
  else:
    expected = ('repo --name=ciq-sigcloud-next-nonfree-10 --baseurl='
                '"%s/public/files/ciq-scn-10/ciq-scn-10-nonfree.%s"' %
                (AZURE_EASTUS, arch))
  assert nonfree == [expected]


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_scn_vars_are_moved_to_the_azure_mirrors(ks, tmp_path):
  version, _ = _target(ks)
  vars_dir = tmp_path / 'dnf-vars'
  shutil.copytree(_fixture_vars(version), vars_dir)

  for line in _var_printf_lines(ks.read_text()):
    subprocess.run(
        ['bash', '-c', line.replace('/etc/dnf/vars/', str(vars_dir) + '/')],
        check=True)

  assert (vars_dir / 'scnbaseurl1').read_text() == AZURE_EASTUS + '\n'
  assert (vars_dir / 'scnbaseurl2').read_text() == AZURE_SOUTHEASTASIA + '\n'


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_scn_vars_are_moved_before_the_first_dnf_call(ks):
  text = ks.read_text()
  first_dnf = re.search(r'^dnf ', text, re.MULTILINE)
  var_printf = VAR_PRINTF_RE.search(text)

  assert first_dnf and var_printf
  assert var_printf.start() < first_dnf.start()


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_azure_mirror_is_verified_at_build_time(ks):
  text = ks.read_text()

  assert 'curl -fsS -o /dev/null' in text


@pytest.mark.parametrize('ks', SCN_KICKSTARTS, ids=_ids(SCN_KICKSTARTS))
def test_mirror_is_configured_before_first_dnf_call(ks):
  text = ks.read_text()
  first_dnf = re.search(r'^dnf ', text, re.MULTILINE)
  rewrite = text.find('/etc/yum.repos.d/ciq-sigcloud-next.repo')

  assert first_dnf and rewrite != -1
  assert rewrite < first_dnf.start()


@pytest.mark.parametrize('ks', SCN_KICKSTARTS, ids=_ids(SCN_KICKSTARTS))
def test_post_output_uses_the_kickstarts_serial_console(ks):
  ttys = set(re.findall(r'^exec &> (/dev/\S+)$', ks.read_text(), re.MULTILINE))

  assert ttys == {'/dev/ttyAMA0' if 'arm64' in ks.name else '/dev/ttyS0'}


@pytest.mark.parametrize('ks', SCN10_KICKSTARTS, ids=_ids(SCN10_KICKSTARTS))
def test_scn10_post_output_uses_the_kickstarts_serial_console(ks):
  text = ks.read_text()
  ttys = set(re.findall(r'--log=(/dev/\S+)', text))

  assert ttys == {'/dev/ttyAMA0' if 'arm64' in ks.name else '/dev/ttyS0'}


@pytest.mark.parametrize('ks', SCN_KICKSTARTS, ids=_ids(SCN_KICKSTARTS))
def test_repo_rewrite_puts_mirror_first_and_azure_fallback(ks, tmp_path):
  version, _ = _target(ks)
  repo = tmp_path / 'ciq-sigcloud-next.repo'
  vars_dir = tmp_path / 'dnf-vars'
  shutil.copy(FIXTURES / 'ciq-sigcloud-next.repo', repo)
  shutil.copytree(_fixture_vars(version), vars_dir)
  text = ks.read_text()

  for cmd in _var_printf_lines(text) + re.findall(
      r'^sed -i .* /etc/yum\.repos\.d/ciq-sigcloud-next\.repo$',
      text, re.MULTILINE):
    subprocess.run(
        ['bash', '-c', cmd
         .replace('/etc/yum.repos.d/ciq-sigcloud-next.repo', str(repo))
         .replace('/etc/dnf/vars/', str(vars_dir) + '/')],
        check=True)

  values = {
      p.name: p.read_text().strip()
      for p in sorted(vars_dir.iterdir()) if p.name.startswith('scn')
  }
  before = configparser.RawConfigParser()
  before.read(FIXTURES / 'ciq-sigcloud-next.repo')
  after = configparser.RawConfigParser()
  after.read(repo)
  baseurls = [_expand_vars(u, values) for u in
              after.get('ciq-sigcloud-next', 'baseurl').split()]
  fallback = '%s%s/ciq-sigcloud-next-$releasever.$arch' % (
      values['scncontentdir'], values['scnproduct'])
  assert baseurls == [
      '%s/pub/sigcloud-next$releasever-$basearch/' % GCP_MIRROR,
      AZURE_EASTUS + fallback,
      AZURE_SOUTHEASTASIA + fallback,
  ]
  for section in before.sections():
    for key, value in before.items(section):
      if (section, key) != ('ciq-sigcloud-next', 'baseurl'):
        assert after.get(section, key) == value, (section, key)
  assert after.sections() == before.sections()


@pytest.mark.parametrize('ks', SCN10_KICKSTARTS, ids=_ids(SCN10_KICKSTARTS))
def test_scn10_repos_expand_to_the_azure_mirrors(ks, tmp_path):
  vars_dir = tmp_path / 'dnf-vars'
  shutil.copytree(_fixture_vars('10'), vars_dir)

  for line in _var_printf_lines(ks.read_text()):
    subprocess.run(
        ['bash', '-c', line.replace('/etc/dnf/vars/', str(vars_dir) + '/')],
        check=True)

  values = {
      p.name: p.read_text().strip()
      for p in sorted(vars_dir.iterdir()) if p.name.startswith('scn')
  }
  for repo_file, repo_id, suffix in [
      ('ciq-sigcloud-next.repo', 'ciq-sigcloud-next',
       '/ciq-scn-$releasever.$arch'),
      ('ciq-sigcloud-next-nonfree.repo', 'ciq-sigcloud-next-nonfree',
       '/ciq-scn-$releasever-nonfree.$arch'),
  ]:
    parser = configparser.RawConfigParser()
    parser.read(FIXTURES / 'el10' / repo_file)
    baseurls = [_expand_vars(u, values) for u in
                parser.get(repo_id, 'baseurl').split()]
    assert baseurls == [
        '%s/public/files/ciq-scn-10%s' % (AZURE_EASTUS, suffix),
        '%s/public/files/ciq-scn-10%s' % (AZURE_SOUTHEASTASIA, suffix),
    ]


@pytest.mark.parametrize('ks', ALL_SCN_KICKSTARTS, ids=_ids(ALL_SCN_KICKSTARTS))
def test_kickstarts_do_not_use_the_mirror_placeholder(ks):
  assert '@SCN_MIRROR_REGION@' not in ks.read_text()
