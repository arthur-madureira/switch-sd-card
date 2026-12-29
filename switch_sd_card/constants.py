USER_AGENT = "kefir-like-pack-builder/1.1"
GITHUB_RELEASE_API = "https://api.github.com/repos/{repo}/releases/latest"
GITHUB_TAG_RELEASE_API = "https://api.github.com/repos/{repo}/releases/tags/{tag}"
GITHUB_COMMIT_API = "https://api.github.com/repos/{repo}/commits/{ref}"
DEFAULT_PACK_REPO = "arthur-madureira/switch-sd-card"
# rashevskyv/kefir@master migrated to Kefir 3 and removed nyx.ini, uberhand/, and linkalho.
# Tag 807 preserves all expected neutral config files, Linkalho, and Uberhand scripts.
DEFAULT_KEFIR_REF = "807"
KEFIR_README_URL_TEMPLATE = "https://raw.githubusercontent.com/rashevskyv/kefir/{ref}/README.md"
KEFIR_ARCHIVE_URL_TEMPLATE = "https://api.github.com/repos/rashevskyv/kefir/zipball/{ref}"
KEFIR_README_URL = "https://raw.githubusercontent.com/rashevskyv/kefir/master/README.md"
KEFIR_ARCHIVE_URL = "https://codeload.github.com/rashevskyv/kefir/zip/refs/heads/master"


def kefir_readme_url(ref: str = DEFAULT_KEFIR_REF) -> str:
    return KEFIR_README_URL_TEMPLATE.format(ref=ref)


def kefir_archive_url(ref: str = DEFAULT_KEFIR_REF) -> str:
    return KEFIR_ARCHIVE_URL_TEMPLATE.format(ref=ref)
TINFOIL_DOWNLOAD_PAGE_URL = "https://tinfoil.io/Download"
ATMOSPHERE_REPO = "Atmosphere-NX/Atmosphere"
DEFAULT_HEKATE_BOOTWAIT_SECONDS = 3
PLACEHOLDER_URL = "https://SEU-HOST-AQUI/exemplo/kefir-like-pack.zip"
NXLINKS_URL = "https://raw.githubusercontent.com/HamletDuFromage/nx-links/master/nx-links.json"
AMIIBOAPI_URL = "https://www.amiiboapi.org/api/amiibo/"
AMIIBOAPI_FALLBACK_URL = "https://raw.githubusercontent.com/N3evin/AmiiboAPI/master/database/amiibo.json"
