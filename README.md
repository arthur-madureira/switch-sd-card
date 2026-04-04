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

Os scripts na raiz do repositorio sao wrappers finos para manter a compatibilidade com o fluxo atual:

- `build_kefir_like_pack.py`
- `export_kefir_like_pack_for_aio.py`
- `generate_aio_upstream_listing.py`

## Uso

```powershell
python .\build_kefir_like_pack.py --list-only
python .\build_kefir_like_pack.py .\NSW-build
python .\build_kefir_like_pack.py --atmosphere-version 1.9.0
python .\build_kefir_like_pack.py --release-tag CTCaer/hekate=v6.4.0
python .\export_kefir_like_pack_for_aio.py .\NSW-build
python .\generate_aio_upstream_listing.py
```

## Testes

```powershell
python -m unittest discover -s tests
```

## Observacoes

- O builder prioriza releases oficiais/upstream. Componentes sem binario distribuido publicamente no repo oficial, como `Linkalho` e os scripts customizados do Uberhand, podem ser copiados do repositorio do Kefir.
- Alguns componentes tambem podem ser gerados dinamicamente, como a biblioteca de amiibos do `emuiibo`, usando o endpoint oficial do `AmiiboAPI` e fallback para o espelho publico do banco quando necessario.
- O padrao continua sendo sempre a release mais recente de cada componente.
- O Atmosphere pode ser fixado com `--atmosphere-version`, e qualquer item baseado em tag pode receber override com `--release-tag ALVO=TAG`.
- O `payload.bin` gerado na raiz aponta para o Hekate.
- O `hekate_ipl.ini` e ajustado para aguardar `3` segundos e fazer autoboot para `sysNAND + Atmosphere`.
