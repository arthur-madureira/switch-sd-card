from __future__ import annotations

from .models import AssetSpec, RepoCopySpec


SUPPORTED_COMPONENTS: tuple[AssetSpec, ...] = (
    AssetSpec(
        repo="Atmosphere-NX/Atmosphere",
        display_name="Atmosphere (substitui Kefirosphere)",
        prefix="atmosphere-",
        suffix=".zip",
        extract=True,
        readme_matches=("Kefirosphere", "Atmosphere"),
        notes=(
            "Inclui hbmenu e Daybreak dentro do zip oficial do Atmosphere.",
            "Nao aplica patches ou alteracoes proprias do Kefir.",
        ),
    ),
    AssetSpec(
        repo="Atmosphere-NX/Atmosphere",
        display_name="fusee.bin",
        exact_name="fusee.bin",
        install_to=("bootloader/payloads/fusee.bin",),
        readme_matches=("Atmosphere",),
    ),
    AssetSpec(
        repo="CTCaer/hekate",
        display_name="hekate + Nyx",
        contains="_Nyx_",
        suffix=".zip",
        extract=True,
        readme_matches=("hekate",),
        notes=("Extrai o bootloader oficial do hekate.",),
    ),
    AssetSpec(
        repo="CTCaer/hekate",
        display_name="payload do hekate",
        prefix="hekate_ctcaer_",
        suffix=".bin",
        install_to=("bootloader/payloads/hekate.bin",),
        readme_matches=("hekate",),
        post_install="install_hekate_payload_aliases",
        notes=(
            "Tambem gera payload.bin na raiz, atmosphere/reboot_payload.bin e bootloader/update.bin.",
        ),
    ),
    AssetSpec(
        repo="suchmememanyskill/TegraExplorer",
        display_name="TegraExplorer",
        exact_name="TegraExplorer.bin",
        install_to=("bootloader/payloads/TegraExplorer.bin",),
        readme_matches=("TegraExplorer",),
        notes=(
            "O fork citado no README do Kefir nao publica releases; o script usa o upstream que publica TegraExplorer.bin.",
        ),
    ),
    AssetSpec(
        repo="Kofysh/Lockpick_RCM",
        display_name="Lockpick_RCM",
        exact_name="Lockpick_RCM.bin",
        install_to=("bootloader/payloads/Lockpick_RCM.bin",),
        notes=("Instala o payload do Lockpick_RCM para ser executado via Hekate.",),
    ),
    AssetSpec(
        repo="ITotalJustice/sphaira",
        display_name="Sphaira",
        exact_name="sphaira.zip",
        extract=True,
        readme_matches=("Sphaira",),
    ),
    AssetSpec(
        repo="XorTroll/emuiibo",
        display_name="emuiibo",
        exact_name="emuiibo.zip",
        extract=True,
        post_install="flatten_sdout_and_disable_emuiibo_autoboot",
        notes=(
            "Instala o sysmodule e o overlay oficiais do emuiibo.",
            "Vai desligado por padrao no boot (sem boot2.flag) para economizar memoria de sysmodules; ative quando quiser pelo ovlSysmodules.ovl.",
        ),
    ),
    AssetSpec(
        repo="amiiboapi.org",
        display_name="Biblioteca completa de amiibos para emuiibo",
        generator="amiiboapi_emuiibo_full_set",
        notes=(
            "Gera a estrutura em sd:/emuiibo/amiibo com a lista completa vinda do AmiiboAPI.",
            "Se o endpoint oficial do AmiiboAPI estiver indisponivel, usa o espelho oficial do banco mantido no repositorio N3evin/AmiiboAPI.",
        ),
    ),
    AssetSpec(
        repo="rashevskyv/kefir",
        display_name="Linkalho",
        readme_matches=("Linkalho",),
        notes=("Copia o binario pronto distribuido pelo repositorio do Kefir, porque o repo oficial do Linkalho nao publica releases.",),
        repo_copy_specs=(RepoCopySpec("switch/linkalho", "switch/linkalho", is_dir=True),),
    ),
    AssetSpec(
        repo="rashevskyv/DBIPatcher",
        display_name="DBI (DBIPatcher)",
        exact_name="DBI.nro",
        install_to=("switch/DBI/DBI.nro",),
        readme_matches=("DBI",),
        notes=(
            "Instala o DBI.nro mais recente do DBIPatcher.",
            "Para traducao, mantenha translation_en.bin ou translation_ptbr.bin copiado como switch/DBI/translation.bin.",
        ),
    ),
    AssetSpec(
        repo="rashevskyv/DBIPatcher",
        display_name="DBI Traducao EN (DBIPatcher)",
        exact_name="translation_en.bin",
        install_to=("switch/DBI/translation_en.bin", "switch/DBI/translation.bin"),
        readme_matches=("DBI",),
        notes=(
            "Mantem a traducao EN em switch/DBI/translation_en.bin.",
            "Se PT-BR tambem for selecionado, ele sobrescreve apenas o arquivo ativo switch/DBI/translation.bin.",
        ),
    ),
    AssetSpec(
        repo="rashevskyv/DBIPatcher",
        display_name="DBI Traducao PT-BR (DBIPatcher)",
        exact_name="translation_ptbr.bin",
        install_to=("switch/DBI/translation_ptbr.bin", "switch/DBI/translation.bin"),
        readme_matches=("DBI",),
        notes=(
            "Mantem a traducao PT-BR em switch/DBI/translation_ptbr.bin.",
            "Quando EN e PT-BR sao instalados juntos, PT-BR fica ativa em switch/DBI/translation.bin por ser aplicada por ultimo.",
        ),
    ),
    AssetSpec(
        repo="tinfoil.io/Download",
        display_name="Tinfoil NRO (Self Installer)",
        release_resolver="tinfoil_self_installer",
        extract=True,
        readme_matches=("Tinfoil",),
        notes=(
            "Extrai o self-installer oficial, incluindo switch/tinfoil/tinfoil.nro.",
            "Tambem instala os arquivos auxiliares oficiais dentro de switch/tinfoil/.",
        ),
    ),
    AssetSpec(
        repo="exelix11/SwitchThemeInjector",
        display_name="NXThemes Installer",
        exact_name="NXThemesInstaller.nro",
        install_to=("switch/NxThemesInstaller/NxThemesInstaller.nro",),
        readme_matches=("NXThemes Installer",),
    ),
    AssetSpec(
        repo="o0Zz/sys-con",
        display_name="sys-con",
        prefix="sys-con-",
        suffix=".zip",
        extract=True,
        post_install="disable_sys_con_autoboot",
        readme_matches=("sys-con",),
        notes=(
            "Vai desligado por padrao no boot (sem boot2.flag) para economizar memoria de sysmodules; ative sob demanda pelo ovlSysmodules.ovl.",
        ),
    ),
    AssetSpec(
        repo="ndeadly/MissionControl",
        display_name="Mission Control",
        prefix="MissionControl-",
        suffix=".zip",
        extract=True,
        readme_matches=("Mission Control",),
    ),
    AssetSpec(
        repo="impeeza/sys-patch",
        display_name="sys-patch",
        prefix="sys-patch-v",
        suffix=".zip",
        extract=True,
        notes=(
            "Extrai o zip oficial ja com o sysmodule em atmosphere/contents/420000000000000B e o overlay em switch/.overlays/sys-patch-overlay.ovl.",
        ),
    ),
    AssetSpec(
        repo="ppkantorski/Ultrahand-Overlay",
        display_name="Ultrahand Overlay",
        exact_name="sdout.zip",
        extract=True,
        readme_matches=("Ultrahand", "Uberhand"),
        notes=(
            "Substitui o Uberhand pelo Ultrahand (compativel com libultrahand e HOS 21/22/23+), incluindo temas, sons e idiomas em config/ultrahand/.",
        ),
    ),
    AssetSpec(
        repo="rashevskyv/kefir",
        display_name="Pacotes e config do Ultrahand (Kefir)",
        release_tag="master",
        notes=(
            "Instala o pacote Semi-Stock/Reboot/Shutdown em switch/.packages/package.ini e config/ultrahand/config.ini do Kefir 3.",
        ),
        repo_copy_specs=(
            RepoCopySpec("switch/.packages/package.ini", "switch/.packages/package.ini"),
            RepoCopySpec("config/ultrahand/config.ini", "config/ultrahand/config.ini"),
        ),
    ),
    AssetSpec(
        repo="ppkantorski/nx-ovlloader",
        display_name="nx-ovlloader",
        exact_name="nx-ovlloader.zip",
        extract=True,
        readme_matches=("nx-ovlloader",),
        notes=("Fork mantido compativel com HOS 21/22+ (Title ID 420000000007E51A).",),
    ),
    AssetSpec(
        repo="proferabg/EdiZon-Overlay",
        display_name="ovlEdiZon.ovl",
        exact_name="ovlEdiZon.ovl",
        install_to=("switch/.overlays/ovlEdiZon.ovl",),
        readme_matches=("ovlEdiZon.ovl",),
    ),
    AssetSpec(
        repo="ppkantorski/ovl-sysmodules",
        display_name="ovlSysmodules.ovl",
        exact_name="ovlSysmodules.ovl",
        install_to=("switch/.overlays/ovlSysmodules.ovl",),
        readme_matches=("ovlSysmodules.ovl",),
        notes=("Fork mantido com libultrahand compativel com HOS 21/22+.",),
    ),
    AssetSpec(
        repo="aoihera/NX-Activity-Log",
        display_name="NX-Activity-Log",
        prefix="NX-Activity-Log",
        suffix=".zip",
        extract=True,
        readme_matches=("NX-Activity-Log",),
        notes=("Extrai switch/NX-Activity-Log/NX-Activity-Log.nro.",),
    ),
    AssetSpec(
        repo="HamletDuFromage/aio-switch-updater",
        display_name="AIO-Switch-Updater",
        exact_name="aio-switch-updater.zip",
        extract=True,
        notes=(
            "Extrai switch/aio-switch-updater/aio-switch-updater.nro para atualizar o pack diretamente pelo Switch.",
        ),
    ),
    AssetSpec(
        repo="switch-sd-card/aio-config",
        display_name="Config do AIO-Switch-Updater (custom_packs.json)",
        generator="aio_custom_packs_config",
        notes=(
            "Pre-configura config/aio-switch-updater/custom_packs.json apontando para as releases deste pack.",
        ),
    ),
    AssetSpec(
        repo="switch-sd-card/atmosphere-config",
        display_name="Configs ajustadas do Atmosphere (system_settings.ini e override_config.ini)",
        generator="atmosphere_tuned_configs",
        notes=(
            "Configura USB 3.0 forcado, cheats desativados por padrao com salvamento de toggles, reboot para payload (Hekate), auto-reboot em 5s apos fatal, bloqueio OLSC, Album abrindo normalmente sem modo applet e R + qualquer jogo/app abrindo hbmenu em Full RAM.",
        ),
    ),
    AssetSpec(
        repo="switch-sd-card/hekate-config",
        display_name="Configuracao do Hekate (hekate_ipl.ini)",
        generator="hekate_ipl_config",
        notes=(
            "Gera bootloader/hekate_ipl.ini limpo com autoboot 3s, updater2p=1 e entradas pkg3=atmosphere/package3 para sysNAND, emuMMC e Stock.",
        ),
    ),
    AssetSpec(
        repo="rashevskyv/kefir",
        display_name="Patches exefs_patches extras (Kefir)",
        release_tag="master",
        notes=(
            "Inclui nfim_ctest, SaltyNX_Fixes, disable_ca_verification, nim_browser_check, disable_remap_dialog, capsrv_debug, vi_debug e am_dev_function.",
        ),
        repo_copy_specs=(
            RepoCopySpec("atmosphere/exefs_patches/nfim_ctest", "atmosphere/exefs_patches/nfim_ctest", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/SaltyNX_Fixes", "atmosphere/exefs_patches/SaltyNX_Fixes", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/disable_ca_verification", "atmosphere/exefs_patches/disable_ca_verification", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/nim_browser_check", "atmosphere/exefs_patches/nim_browser_check", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/disable_remap_dialog", "atmosphere/exefs_patches/disable_remap_dialog", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/capsrv_debug", "atmosphere/exefs_patches/capsrv_debug", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/vi_debug", "atmosphere/exefs_patches/vi_debug", is_dir=True),
            RepoCopySpec("atmosphere/exefs_patches/am_dev_function", "atmosphere/exefs_patches/am_dev_function", is_dir=True),
        ),
    ),
)


KEFIR_SAFE_COPY_SPECS: tuple[RepoCopySpec, ...] = (
    RepoCopySpec("boot.ini", "boot.ini"),
    RepoCopySpec("exosphere.ini", "exosphere.ini"),
    RepoCopySpec("bootloader/ini/atmostock.ini", "bootloader/ini/atmostock.ini", transform="sanitize_hekate_ini"),
    RepoCopySpec("bootloader/nyx.ini", "bootloader/nyx.ini"),
    RepoCopySpec(
        "config/MissionControl/missioncontrol.ini.template",
        "config/MissionControl/missioncontrol.ini.template",
        overwrite_existing=False,
    ),
    RepoCopySpec("config/sphaira/config.ini", "config/sphaira/config.ini"),
    RepoCopySpec("config/sys-con", "config/sys-con", is_dir=True, overwrite_existing=False),
)


EXCLUDED_COMPONENTS: tuple[tuple[str, str], ...] = (
    ("Pacotes de sigpatches estaticos", "omitido: o builder nao inclui packs genericos de sigpatches; use sys-patch se quiser esse comportamento via upstream oficial"),
    ("Kefir Updater", "omitido: componente proprio do Kefir"),
    ("Patches, logos e ajustes exclusivos do Kefir", "omitido: conteudo proprio do pacote Kefir"),
)
