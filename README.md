# Fluxa — editor leve de diagramas (estilo Visio)


Aplicativo desktop nativo (Python + Qt/PySide6) para fluxogramas, diagramas de rede, UML e diagramas em geral.
Feito para rodar bem em máquinas modestas (testado como alvo: Windows 11, Core i3-2400, 8 GB).

## Como gerar o executável no Windows
1. Instale o **Python 3.10+ (64 bits)** de python.org (marque "Add python.exe to PATH").
2. Dê dois cliques em **`build_windows.bat`**. Ele cria um ambiente virtual, instala o PySide6-Essentials e o PyInstaller e gera `dist\Fluxa\Fluxa.exe`.
3. Copie a pasta `dist\Fluxa` para onde quiser e crie um atalho para `Fluxa.exe`.

**A pasta `dist\Fluxa` é portátil:** ela já contém o Python e o Qt embutidos. Copie a pasta inteira para qualquer PC com Windows 64 bits e abra o `Fluxa.exe`; não é preciso instalar nada. Só o `.exe` sozinho não funciona, porque ele depende dos outros arquivos da pasta.

**Instalador (`Fluxa-Setup.exe`):** instale o [Inno Setup 6](https://jrsoftware.org/isdl.php) (gratuito) na máquina de build e rode o `build_windows.bat` de novo. Ele gera `Output\Fluxa-Setup.exe`, um arquivo único que instala o Fluxa sem Python e cria:
- atalhos no Menu Iniciar e na Área de Trabalho;
- a associação dos arquivos `.fluxa` ao programa;
- o desinstalador no Painel de Controle.

Por não ser assinado digitalmente, o Windows SmartScreen pode avisar na primeira execução. Clique em "Mais informações" → "Executar assim mesmo".

Para apenas rodar sem gerar .exe: `run_windows.bat`.
Alternativa sem Python local: envie a pasta para um repositório GitHub. O workflow `.github/workflows/build-windows.yml` gera o instalador `Fluxa-Setup.exe` e a versão portátil como artefatos para download.

## Recursos
- **Biblioteca de formas**: fluxograma (19), contêineres e raias, formas básicas (21), rede (18 ícones), UML (15). Tem busca, que ignora acentos e procura também pela categoria.
- **Pacotes SVG personalizados**: menu *Biblioteca → Importar SVGs / Importar pasta*. Os pacotes ficam em `%APPDATA%\Fluxa\packs`, e os SVGs usados são gravados dentro do arquivo `.fluxa`, que abre em qualquer PC. Também dá para arrastar arquivos .svg do Explorer direto para a página.
- **Conectores**: colagem dinâmica (escolhe o melhor lado sozinho) e roteamento ortogonal que desvia de obstáculos, além dos modos reta e curva. Há 8 tipos de ponta e estilos UML prontos (herança, realização, associação, dependência, agregação, composição), com rótulo central e textos de multiplicidade nas pontas.
- **Conexão rápida**: passe o mouse sobre uma forma e clique numa seta azul para criar e conectar a próxima forma; ou arraste a seta até outra forma.
- **Raias e zonas**: são contêineres; mover um contêiner leva junto as formas que estão dentro dele, inclusive zonas aninhadas.
- **Edição**: digite com a forma selecionada (ou F2, ou duplo clique). Classes UML têm três compartimentos e se ajustam ao conteúdo.
- **Organizar**: alinhar, distribuir, mesmo tamanho, agrupar, ordem de camadas, girar e guias inteligentes.
- **Páginas** múltiplas, exportação **PNG/SVG/PDF**, autosalvamento com recuperação após falha e arquivos recentes.

## Arquivos do Microsoft Visio
| Formato | O que o Fluxa faz |
|---|---|
| `.vsdx` Desenho | Abre, edita e salva no mesmo formato |
| `.vsdm` Desenho com macros | Abre, edita e salva **preservando o projeto VBA intacto** (as macros não são executadas pelo Fluxa) |
| `.vstx` / `.vstm` Modelo | Abre como um desenho novo (como no Visio); salva como modelo ou desenho |
| `.vssx` / `.vssm` Estêncil | Importa os mestres como pacote da biblioteca; qualquer pacote pode ser exportado como `.vssx` |
| `.vsd` / `.vdw` (binários antigos) | Detectados e explicados: salve como `.vsdx` no Visio e abra no Fluxa |

**Modo de compatibilidade:** ao abrir um arquivo do Visio aparece uma barra amarela. Os recursos que não sobrevivem no formato do Visio ficam desativados enquanto você edita (classes UML inteligentes, raias e contêineres). A barra traz o **relatório da importação**, com o que foi convertido de forma aproximada e o que o Fluxa não reproduz, e o botão **Converter para .fluxa**.

**Conversor em lote:** use *Arquivo → Converter arquivos do Visio…*. Ele converte arquivos soltos ou pastas inteiras para `.fluxa` e mostra uma tabela com o resultado de cada arquivo. O relatório pode ser salvo em `.txt`.

**O que é mantido na conversão:**
- formas, inclusive desenhos livres, arcos, elipses, polilinhas e grupos com rotação e espelhamento;
- herança de mestres, estilos e cores de tema;
- textos com fonte, tamanho, cor, negrito, itálico, alinhamento e texto girado;
- conectores ligados aos pontos de conexão exatos, com o traçado original e as pontas de seta;
- imagens PNG, JPEG e GIF;
- várias páginas;
- dados de forma (aparecem no painel Propriedades e voltam ao Visio ao salvar).

**O que é aproximado ou perdido** (sempre indicado no relatório): gradientes, sombras, splines/NURBS (convertidas em linhas), imagens EMF/WMF, hiperlinks, camadas, comentários, fórmulas da ShapeSheet e conexões de dados.

> A compatibilidade com o Visio foi verificada pela especificação oficial da Microsoft, com um arquivo gerado pelo próprio Visio e com o leitor independente do LibreOffice. Ela ainda não foi verificada no Visio em si.

## Atalhos principais
| Ação | Atalho |
|---|---|
| Copiar / Recortar / Colar / Duplicar | Ctrl+C / Ctrl+X / Ctrl+V / Ctrl+D |
| Desfazer / Refazer | Ctrl+Z / Ctrl+Y |
| Duplicar arrastando | Ctrl + arrastar |
| Somar à seleção | Shift + clique ou retângulo de seleção |
| Ponteiro / Texto / Conector | Ctrl+1 / Ctrl+2 / Ctrl+3 |
| Agrupar / Desagrupar | Ctrl+G / Ctrl+Shift+G |
| Frente / Trás | Ctrl+Shift+F / Ctrl+Shift+B |
| Girar 90° | Ctrl+R / Ctrl+L |
| Zoom | Ctrl+roda, Ctrl + / Ctrl −, Ctrl+0 (ajustar) |
| Mover a vista | botão do meio ou Espaço + arrastar |
| Ignorar grade ao arrastar | Alt |

F1 dentro do programa mostra a lista completa.

## Estrutura do código
`fluxa/shapes.py` (formas), `items.py` (formas, contêineres, classes UML, conectores e roteamento), `scene.py` (interação), `view.py` (zoom/pan/arrastar), `commands.py` (desfazer), `document.py` (salvar/exportar), `library.py` (biblioteca e pacotes SVG), `properties.py` (painel), `window.py` (janela).

## Desenvolvimento
```bat
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run_fluxa.py
```
Testes automáticos (rodam sem janela): `python tests\smoke_test.py` e `python tests\visio_ui_test.py`.

A cada `push`, o GitHub Actions gera o instalador `Fluxa-Setup.exe` e a versão portátil. Os dois ficam na aba **Actions**, em *Artifacts*.

Para gerar diagramas com o Claude, veja `docs/gerar-diagramas-com-ia.md`.
