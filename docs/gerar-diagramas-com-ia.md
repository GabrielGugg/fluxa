# Gerar diagramas para o Fluxa com uma IA

O `.fluxa` é JSON. Uma IA (ou um script) pode gerar o arquivo diretamente. Depois é só abrir no Fluxa e ajustar.

```json
{"app": "Fluxa", "version": 1, "pages": [{"name": "Pedidos", "items": [
  {"type": "shape", "id": "lane1", "shape": "lane_h", "x": 450, "y": 90, "w": 900, "h": 180, "z": 0, "text": "Vendas"},
  {"type": "shape", "id": "ini", "shape": "fc_terminator", "x": 140, "y": 90, "z": 10, "text": "Início"},
  {"type": "shape", "id": "p1", "shape": "fc_process", "x": 340, "y": 90, "z": 11, "text": "Cadastrar pedido"},
  {"type": "connector", "id": "c1", "z": 100, "src": {"id": "ini", "port": null}, "dst": {"id": "p1", "port": null}}
]}]}
```

**Formas:**
- `x`/`y` são o **centro** da forma, em pixels, com y crescendo para baixo.
- `w`/`h`, `style` e `text` são opcionais.
- Raias precisam de `z` menor que as formas que ficam dentro delas.

**Tipos de forma:**
- **Fluxograma:** `fc_terminator`, `fc_process`, `fc_decision`, `fc_data`, `fc_document`, `fc_database`, `fc_predefined`, `fc_manual_input`, `fc_delay`, `fc_offpage`, `fc_connector`, `fc_note`
- **Raias e contêineres:** `lane_h`, `lane_v`, `container`, `zone`
- **Texto solto:** `text`
- **Outros:** formas básicas (`rect`, `rrect`, `ellipse`…), ícones de rede (`net_*`) e UML (`uml_class`, `uml_actor`…)

**Conectores:**
- `port: null` deixa o Fluxa escolher o melhor lado e desviar das formas.
- Para fixar o lado, use 0 (topo), 1 (direita), 2 (base) ou 3 (esquerda).
- `style` aceita `end`/`start` (`arrow`, `open`, `triangle`, `diamond`, `none`), `dash` e `routing` (`orthogonal`, `straight`, `curved`).

Veja um exemplo completo em `exemplos/modelo-minimo.fluxa`.
