# switch-sd-card

Ferramentas para montar um pacote de microSD de Nintendo Switch a partir de releases upstream, com foco em uma composicao no estilo do Kefir sem empacotar o conteudo proprietario do projeto original.

## Estrutura

- `switch_sd_card/catalog.py`: catalogo estatico de componentes suportados, arquivos neutros do Kefir e itens propositalmente excluidos.
- `switch_sd_card/http.py`: cliente HTTP/upstream, incluindo resolucao de releases do GitHub e da pagina oficial do Tinfoil.
- `switch_sd_card/hooks.py`: hooks de pos-instalacao e transforms de texto para arquivos como `hekate_ipl.ini`.
- `switch_sd_card/installer.py`: download, extracao segura de ZIP e copia da camada neutra do Kefir.
- `switch_sd_card/builder.py`: orquestracao do build.
- `switch_sd_card/cli_build.py`: CLI do builder principal.
- `switch_sd_card/aio_export.py`: empacotamento para AIO-Switch-Updater.
- `switch_sd_card/aio_listing.py`: levantamento do que ja existe no AIO e do que exige reempacotamento.
- `switch_sd_card/ci_release.py`: resolucao de versoes, deteccao de mudancas por fingerprint e geracao de artefatos para GitHub Releases.
- `pack_profiles.json`: perfis declarativos de pacotes mantidos automaticamente pelo GitHub Actions (`latest`, `ams-1.11.0`).

Os scripts na raiz do repositorio sao wrappers finos para manter a compatibilidade com o fluxo atual:

- `build_kefir_like_pack.py`
- `export_kefir_like_pack_for_aio.py`
- `generate_aio_upstream_listing.py`

## Uso

```powershell
python .\build_kefir_like_pack.py --list-only
python .\build_kefir_like_pack.py .\NSW-build
python .\build_kefir_like_pack.py --atmosphere-version 1.11.0 --kefir-ref 807
python .\build_kefir_like_pack.py --release-tag CTCaer/hekate=v6.4.0
python .\export_kefir_like_pack_for_aio.py .\NSW-build
python .\generate_aio_upstream_listing.py
```

## Testes

```powershell
python -m unittest discover -s tests
```

## GitHub Actions

- `.github/workflows/ci.yml`: executa a suite `unittest` em todo `push` para `main` e `pull_request`.
- `.github/workflows/update-packs.yml`: verifica diariamente as releases upstream (`06:00 UTC` / `03:00 BRT`) e tambem aceita disparo manual (`Actions > Update Switch SD Packs > Run workflow`) com escolha de perfil (`all`, `latest`, `ams-1.11.0`) e opcao `force`.
  - Compara o `fingerprint` das versoes atuais com o `versions.json` publicado na release existente; so refaz o build quando ha alguma atualizacao upstream (ou com `force=true`).
  - Publica/atualiza as releases `pack-latest` (marcada como Latest) e `pack-ams-1.11.0` com 5 artefatos: ZIP pronto para a raiz do microSD, `kefir_like_manifest.txt`, `aio-switch-updater-custom_packs.json`, `versions.json` (enviado por ultimo para garantir autorrecuperacao em falhas parciais) e `SHA256SUMS.txt` (apos validar o pack com smoke test automatico).
  - No perfil `latest` (sem `force=true`), adia a publicacao automaticamente (`--block-misaligned`) se o `hekate` ainda estiver abaixo da versao de HOS suportada pelo `Atmosphere`.
  - Em caso de falha no workflow, abre/comenta automaticamente uma GitHub Issue com a label `ci-failure` (e fecha automaticamente quando voltar a passar).
  - Para adicionar novos perfis fixados, inclua uma nova entrada em `pack_profiles.json` e adicione o ID em `workflow_dispatch.inputs.profile.options` no workflow `update-packs.yml`.

## Observacoes

- O builder prioriza releases oficiais/upstream com retry automatico, downloads atomicos (`.part` + checagem de `Content-Length` + `testzip()`) e extracao segura contra Zip Slip/symlinks. Componentes sem binario distribuido publicamente no repo oficial, como `Linkalho`, podem ser copiados do repositorio do Kefir.
- Como o branch `master` de `rashevskyv/kefir` migrou para o Kefir 3 (removendo arquivos esperados como `nyx.ini` e `linkalho`), o padrao de `--kefir-ref` agora e a tag `807`, enquanto o pacote/config do `Ultrahand` e as 8 pastas extras de `exefs_patches` sao buscados em `rashevskyv/kefir@master` (com o SHA do commit rastreado no fingerprint do CI).
- O pack inclui `AIO-Switch-Updater` ja pre-configurado (`config/aio-switch-updater/custom_packs.json`) para atualizar o proprio pack diretamente pelo Switch via menu `Custom Downloads`.
- Sysmodules secundarios (`emuiibo` e `sys-con`) vao instalados, porem **desligados por padrao no boot** (sem `flags/boot2.flag`) para preservar o pool de memoria do Atmosphere; basta liga-los sob demanda pelo `ovlSysmodules.ovl`.
- O pack substitui o Uberhand pelo `ppkantorski/Ultrahand-Overlay`, adiciona `NX-Activity-Log` e gera automaticamente `atmosphere/config/system_settings.ini` (USB 3.0 forcado com `usb30_force_enabled = u8!0x1`, cheats desativados por padrao com salvamento de toggles, reboot para payload/Hekate com `power_menu_reboot_function = str!payload`, auto-reboot em 5s apos fatal e bloqueio OLSC) e `atmosphere/config/override_config.ini` (Album abre normalmente sem modo applet; segure `R` ao abrir qualquer jogo/app para abrir o `hbmenu` em Full RAM).
- Alguns componentes tambem podem ser gerados dinamicamente, como a biblioteca de amiibos do `emuiibo`, usando o endpoint oficial do `AmiiboAPI` e fallback para o espelho publico do banco quando necessario.
- O padrao continua sendo sempre a release mais recente de cada componente.
- O Atmosphere pode ser fixado com `--atmosphere-version`, e qualquer item baseado em tag pode receber override com `--release-tag ALVO=TAG`.
- O `payload.bin` gerado na raiz (e `atmosphere/reboot_payload.bin`) aponta para o Hekate.
- O `bootloader/hekate_ipl.ini` e gerado de forma limpa pelo proprio builder com `bootwait=3`, autoboot para `[Atmosphere sysNAND]` (`pkg3=atmosphere/package3` + `emummc_force_disable=1`), entradas `[Atmosphere emuMMC]` e `[Stock sysNAND]`, alem de `updater2p=1` para manter `/atmosphere/reboot_payload.bin` sincronizado automaticamente.
- **AutoRCM:** por alterar diretamente a particao `BOOT0` da eMMC interna do console, nao existe configuracao de arquivo no microSD para liga-lo automaticamente; em consoles V1 (Erista) desbloqueaveis via RCM, ative manualmente uma vez no Hekate em `Tools > Arch bit · RCM · Touch · Pkg1/2 > AutoRCM` (nao aplicavel a Mariko/Lite/OLED).
