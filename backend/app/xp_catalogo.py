"""Catálogo do sistema de XP: curva de níveis (0–1001), temas, classes e títulos.

Tudo aqui é DETERMINÍSTICO e calculado só com inteiros/listas fixas: o mesmo nível sempre
resulta na mesma classe/título, em qualquer máquina. Nada disso é gravado como "verdade" no
banco — o que vale é o livro-razão de XP (xp_eventos); o nível é sempre derivado do XP total.
"""
from __future__ import annotations

from bisect import bisect_right
from math import gcd

NIVEL_MAX = 1001


# --------------------------------------------------------------------------- #
# Curva de XP                                                                  #
# --------------------------------------------------------------------------- #
def xp_acumulado(nivel: int) -> int:
    """XP total necessário para ALCANÇAR `nivel` (nível 0 = 0 XP). Só aritmética inteira."""
    if nivel <= 0:
        return 0
    return 40 * nivel + (nivel * nivel) // 2


LIMIARES: tuple[int, ...] = tuple(xp_acumulado(n) for n in range(NIVEL_MAX + 1))


def nivel_por_xp(xp_total: int) -> int:
    """Maior nível cujo limiar é <= xp_total (limitado a NIVEL_MAX)."""
    if xp_total <= 0:
        return 0
    return min(bisect_right(LIMIARES, xp_total) - 1, NIVEL_MAX)


# --------------------------------------------------------------------------- #
# Temas, classes e vocabulário dos títulos (0 -> 1001)                         #
# --------------------------------------------------------------------------- #
# Nos níveis baixos os títulos são curtos e terrenos ("{B} {A} {C}").
# Conforme sobe para as eras sombrias, divinas e de horror cósmico, entra o epíteto "{D}",
# gerando títulos progressivamente maiores, dramáticos, absurdos e cheios de referências dark/cósmicas.
TEMAS: list[dict] = [
    {
        "id": "mortais", "nome": "Mortais", "emoji": "⚔️", "cor": "#94a3b8", "min": 0, "max": 10,
        "classes": [(0, "Plebeu"), (1, "Lutador"), (3, "Guerreiro"), (5, "Cavaleiro"),
                    (7, "Paladino"), (9, "Capitão de Guerra")],
        "B": ["Valente", "Recruta", "Guardião", "Andarilho"],
        "A": ["Teimoso", "Corajoso", "Humilde", "Resoluto"],
        "C": ["da Vila", "do Mercado", "da Estrada", "da Taverna"],
    },
    {
        "id": "herois", "nome": "Heróis e Lendas", "emoji": "🛡️", "cor": "#f59e0b", "min": 11, "max": 30,
        "classes": [(11, "Campeão"), (14, "Mestre de Armas"), (18, "Herói Lendário"),
                    (22, "Arquimago"), (26, "Semideus")],
        "B": ["Campeão", "Defensor", "Vingador", "Estrategista"],
        "A": ["Lendário", "Inabalável", "Invicto", "Imortalizado"],
        "C": ["das Mil Batalhas", "do Reino Esquecido", "da Torre Dourada", "dos Salões de Prata"],
    },
    {
        "id": "sombras", "nome": "Reino das Sombras", "emoji": "🌑", "cor": "#6366f1", "min": 31, "max": 60,
        "classes": [(31, "Caçador de Demônios"), (38, "Necromante"), (45, "Ceifador de Almas"),
                    (52, "Senhor das Sombras")],
        "B": ["Caçador", "Andarilho", "Carrasco", "Vigia"],
        "A": ["Sombrio", "Silencioso", "Amaldiçoado", "Insone"],
        "C": ["das Noites Sem Lua", "da Catedral de Ossos", "da Névoa Eterna de Yharnam", "dos Corvos Mudos"],
        "D": [
            "Portador da Lanterna Cinzenta",
            "Ungido pelas Cinzas dos Reis Caídos",
            "Que Caminha Entre Túmulos Esquecidos",
        ],
    },
    {
        "id": "inferno", "nome": "Abismo Infernal", "emoji": "🔥", "cor": "#ef4444", "min": 61, "max": 100,
        "classes": [(61, "Cavaleiro da Morte"), (70, "Arauto do Inferno"), (80, "Duque Infernal"),
                    (90, "Arquidemônio")],
        "B": ["Cavaleiro", "Algoz", "Arauto", "Carcereiro", "Cobrador"],
        "A": ["Rubro", "Flamejante", "Implacável", "Condenado"],
        "C": ["do Sétimo Círculo", "das Brasas Eternas", "dos Pactos de Sangue Selados", "do Rio de Enxofre"],
        "D": [
            "Senhor das Correntes Incandescentes",
            "Cujo Nome Faz os Condenados Pagarem em Dia",
            "Forjado na Fornalha Abaixo do Mundo",
        ],
    },
    {
        "id": "celestial", "nome": "Hostes Celestiais", "emoji": "👼", "cor": "#fde68a", "min": 101, "max": 180,
        "classes": [(101, "Serafim"), (120, "Arcanjo"), (140, "Trono Celestial"), (160, "Dominação Divina")],
        "B": ["Serafim", "Sentinela", "Guardião", "Portador", "Oráculo"],
        "A": ["Radiante", " de Seis Asas", "Sagrado", "Incorruptível", "Luminoso"],
        "C": ["das Esferas Superiores", "das Rodas de Olhos Flamejantes", "dos Coros Eternos", "da Aurora Final"],
        "D": [
            "Voz que Ecoa como Sete Trombetas",
            "Juiz Implacável da Balança de Ouro Puro",
            "Diante de Quem Nem as Sombras Mentem",
        ],
    },
    {
        "id": "panteao", "nome": "Panteão Divino", "emoji": "⚡", "cor": "#facc15", "min": 181, "max": 280,
        "classes": [(181, "Deus Menor"), (210, "Deus Antigo"), (240, "Titã Primordial"), (265, "Rei dos Deuses")],
        "B": ["Soberano", "Titã", "Demiurgo", "Patriarca", "Regente"],
        "A": ["Onipotente", "Imortal", "Primordial", "Ancestral", "Eterno"],
        "C": ["do Panteão Esquecido", "dos Mundos Nascentes", "do Olimpo despedaçado",
              "das Eras Douradas", "dos Altares Ciclópicos"],
        "D": [
            "Escultor de Continentes e Destinos Mortais",
            "A Quem Reinos Inteiros Pagam Tributo Eterno",
            "Detentor do Raio que Fende o Próprio Firmamento",
        ],
    },
    {
        "id": "cosmico", "nome": "Ordem Cósmica", "emoji": "🌌", "cor": "#8b5cf6", "min": 281, "max": 420,
        "classes": [(281, "Viajante Estelar"), (320, "Devorador de Estrelas"),
                    (360, "Tecelão de Galáxias"), (390, "Senhor das Nebulosas")],
        "B": ["Viajante", "Devorador", "Tecelão", "Colecionador", "Pastor", "Ceifador"],
        "A": ["Estelar", "Galáctico", "Interdimensional", "Supermassivo", "Insaciável", "Quasárico"],
        "C": ["de Supernovas Agonizantes", "das Nebulosas Mortas", "dos Horizontes de Eventos",
              "do Vácuo Frio Entre Galáxias", "das Constelações Extintas"],
        "D": [
            "Cujo Manto é Costurado com a Luz de Bilhões de Sóis Mortos",
            "Arquiteto Silencioso da Gravidade que Curva o Espaço-Tempo",
            "Que Bebe Quasares em Cálice de Matéria Escura",
        ],
    },
    {
        "id": "horror", "nome": "Horror Cósmico", "emoji": "🐙", "cor": "#10b981", "min": 421, "max": 600,
        "classes": [(421, "Vidente da Loucura"), (460, "Profeta do Abismo"),
                    (500, "Sacerdote de R'lyeh"), (550, "Arauto de Nyarlathotep")],
        "B": ["Vidente", "Profeta", "Arquicultista", "Sumo Sacerdote", "Arauto", "Sussurrador"],
        "A": ["Enlouquecido", "Abissal", "Inominável", "Tentacular", "Sem-Pálpebras", "Não-Euclidiano"],
        "C": ["das Ruínas Submersas de R'lyeh", "do Sono Profundo de Cthulhu", "das Torres Negras de Carcosa",
              "do Mar Sem Fundo de Yuggoth", "dos Mil Olhos que Sangram sob Estrelas Erradas", "da Cidade Sem Nome"],
        "D": [
            "Guardião do Necronomicon Encadernado em Pele de Estrela Morta",
            "Que Ouviu o Rei de Amarelo e Anotou Cada Centavo na Loucura",
            "Cuja Sombra Possui Geometrias que Quebram a Mente Mortal",
        ],
    },
    {
        "id": "entidades", "nome": "Entidades Impronunciáveis", "emoji": "👁️", "cor": "#14b8a6", "min": 601, "max": 750,
        "classes": [(601, "Anomalia Inominável"), (650, "Habitante do Vazio"),
                    (690, "Cria de Shub-Niggurath"), (720, "Avatar do Caos Rastejante")],
        "B": ["Habitante", "Progenitor", "Monólito Vivo", "Parasita Astral", "Avatar", "Emissário"],
        "A": ["Amorfo", "Rastejante", "Blasfemo", "Disforme", "Pulsante", "Antediluviano"],
        "C": ["do Vazio Exterior", "da Cabra Negra dos Bosques com Mil Crias", "do Caos Rastejante de mil Faces",
              "das Fendas Onde a Luz Morre Gritando", "do Pântano Cósmico Anterior à Matéria", "da Carne Estelar Que Pulsa"],
        "D": [
            "Senhor dos Sussurros que Fazem Deuses Antigos Trancarem as Portas",
            "Testemunha Ocular do Nascimento da Escuridão Primordial",
            "Cujo Verdadeiro Nome Dissolve Idiomas e Rasga Pergaminhos",
        ],
    },
    {
        "id": "alem_do_veu", "nome": "Além do Véu", "emoji": "🌀", "cor": "#d946ef", "min": 751, "max": 880,
        "classes": [(751, "Guardião do Portal"), (800, "Ente Além do Tempo"), (850, "Sonho de Azathoth")],
        "B": ["Guardião", "Senhor", "Ente", "Regente", "Oráculo Cego", "Carcereiro"],
        "A": ["Atemporal", "Impensável", "Omnidimensional", "Incompreensível", "Anterior ao Cosmos", "Onisciente"],
        "C": ["do Portal Prateado de Yog-Sothoth", "da Chave Última e do Umbral", "do Tempo Dobrado em Espiral",
              "da Corte Nuclear de Azathoth", "dos Tronos Cegos no Centro do Infinito", "da Flauta Blasfema Sem Som"],
        "D": [
            "Que Existe Simultaneamente no Passado, no Presente e no Fim de Tudo",
            "Maestro da Dança Insana que Impede o Sultão Demoníaco de Acordar",
            "Para Quem Séculos e Galáxias Não Passam de Poeira na Conta",
        ],
    },
    {
        "id": "transcendencia", "nome": "Transcendência", "emoji": "♾️", "cor": "#f472b6", "min": 881, "max": 960,
        "classes": [(881, "Sobre-Entidade"), (910, "Devorador de Realidades"), (935, "Arquiteto do Nada")],
        "B": ["Devorador", "Arquiteto", "Anulador", "Esquecedor", "Tecelão Supremo"],
        "A": ["Absoluto", "Irreal", "Transfinito", "Indizível", "Meta-Existencial"],
        "C": ["de Multiversos Colapsados", "do Nada Anterior ao Big Bang", "das Próprias Leis da Física",
              "de Todas as Linhas do Tempo Possíveis", "do Último Instante da Entropia"],
        "D": [
            "Que Dobra Dimensões Inteiros Como Folhas de um Extrato Infinito",
            "Acima do Bem, do Mal, da Matéria, da Loucura e dos Próprios Deuses Exteriores",
            "Senhor Silencioso do Silêncio que Resta Quando os Universos Apagam",
        ],
    },
    {
        "id": "absoluto", "nome": "O Absoluto", "emoji": "👑", "cor": "#fbbf24", "min": 961, "max": 1001,
        "classes": [(961, "Primordial Anterior ao Tempo"), (985, "Fim de Todas as Eras"),
                    (1000, "Contador Último")],
        "B": ["Último", "Primeiro e Único", "Contador", "Soberano"],
        "A": ["Cósmico", "Final", "Onipresente", "Absoluto"],
        "C": ["de Todas as Eras Mortas e Futuras", "do Livro-Razão Eterno do Abismo",
              "dos Mil e Um Degraus do Infinito", "do Alfa, do Ômega e do Vazio Entre Eles"],
        "D": [
            "Diante de Cujo Saldo o Próprio Azathoth Sonha em Silêncio Obediente",
            "Imperador Incontestável de Cada Átomo, Estrela e Moeda do Multiverso",
            "Aquele que Fechou o Balanço Final Quando a Última Estrela Esfriou",
        ],
    },
]

# Títulos escritos à mão para marcos icônicos (substituem o título gerado).
TITULOS_ESPECIAIS: dict[int, str] = {
    0: "Mendigo de Moedas Soltas",
    1: "Aprendiz do Primeiro Lançamento",
    10: "Veterano das Dez Primeiras Contas",
    50: "Ceifador Silencioso das Sombras Profundas, Portador do Livro Negro das Dívidas Pagas",
    100: "Centurião Infernal dos Mil Registros, Senhor das Brasas que Nunca Apagam",
    250: "Titã Primordial da Balança Imortal, A Quem o Próprio Olimpo Presta Contas",
    420: "Senhor Supremo das Nebulosas Mortas, Que Bebe Supernovas na Beira do Horizonte de Eventos",
    500: ("Sumo Sacerdote Abissal do Sono Sem Fim de R'lyeh, Guardião Insano das Tábuas Não-Euclidianas "
          "Onde Cthulhu Aguarda o Fechamento das Estrelas"),
    666: ("O Contador Abissal do Número da Besta, Cobrador Implacável dos Sete Selos Quebrados "
          "e Arquivista de Todas as Almas em Débito no Abismo"),
    777: ("Sétimo Selo Vivo do Livro-Razão Proibido de Yog-Sothoth, A Chave, o Portal e o Guardião "
          "que Enxerga Através de Todos os Véus do Tempo"),
    900: ("Devorador Transfinito de Realidades e Constelações, Arquiteto Indizível do Vazio que "
          "Engoliu os Próprios Deuses Exteriores"),
    999: ("Penúltimo Suspiro da Criação Antes do Silêncio Absoluto, Regente Onisciente da Corte Cega "
          "no Centro do Caos Nuclear"),
    1000: ("Último Guardião Onipotente do Livro-Razão Cósmico, Senhor das Mil Eras Concluídas "
           "e Soberano Acima das Estrelas Mortas de Carcosa e R'lyeh"),
    1001: ("O Que Contou Até o Fim de Todas as Coisas, Soberano Supremo do Trono Cego de Azathoth "
           "e Imperador Absoluto do Equilíbrio Cósmico — Nenhum Centavo em Nenhum Universo Jamais "
           "Escapou ao Seu Olhar Abissal"),
}


# --------------------------------------------------------------------------- #
# Estruturas derivadas (calculadas uma vez, na importação)                     #
# --------------------------------------------------------------------------- #
def _preparar() -> tuple[list[tuple[int, str, dict]], list[int]]:
    classes: list[tuple[int, str, dict]] = []
    for tema in TEMAS:
        qd = len(tema.get("D", ())) or 1
        total = len(tema["B"]) * len(tema["A"]) * len(tema["C"]) * qd
        qtd_niveis = tema["max"] - tema["min"] + 1
        if total < qtd_niveis:  # falha cedo: vocabulário insuficiente = títulos repetidos
            raise RuntimeError(f"Tema {tema['id']}: {total} combinações < {qtd_niveis} níveis")
        passo = 7
        while gcd(passo, total) != 1:
            passo += 1
        tema["_passo"] = passo
        tema["_total"] = total
        for nivel_min, nome in tema["classes"]:
            classes.append((nivel_min, nome, tema))
    classes.sort(key=lambda c: c[0])
    return classes, [c[0] for c in classes]


_CLASSES, _CLASSES_MIN = _preparar()


def _validar_cobertura() -> None:
    proximo = 0
    for tema in TEMAS:
        if tema["min"] != proximo:
            raise RuntimeError(f"Tema {tema['id']} não começa em {proximo}")
        proximo = tema["max"] + 1
    if proximo != NIVEL_MAX + 1:
        raise RuntimeError("Os temas não cobrem exatamente 0..NIVEL_MAX")


_validar_cobertura()


def tema_do_nivel(nivel: int) -> dict:
    nivel = max(0, min(nivel, NIVEL_MAX))
    for tema in TEMAS:
        if tema["min"] <= nivel <= tema["max"]:
            return tema
    raise RuntimeError("nível fora dos temas")  # inalcançável (cobertura validada)


def classe_do_nivel(nivel: int) -> str:
    nivel = max(0, min(nivel, NIVEL_MAX))
    return _CLASSES[bisect_right(_CLASSES_MIN, nivel) - 1][1]


def titulo_do_nivel(nivel: int) -> str:
    nivel = max(0, min(nivel, NIVEL_MAX))
    if nivel in TITULOS_ESPECIAIS:
        return TITULOS_ESPECIAIS[nivel]
    tema = tema_do_nivel(nivel)
    indice = ((nivel - tema["min"]) * tema["_passo"]) % tema["_total"]  # bijeção: sem repetição no tema
    qb, qa, qc = len(tema["B"]), len(tema["A"]), len(tema["C"])
    b = tema["B"][indice % qb]
    a = tema["A"][(indice // qb) % qa].strip()
    c = tema["C"][(indice // (qb * qa)) % qc]
    base = f"{b} {a} {c}"
    if "D" in tema:
        d = tema["D"][(indice // (qb * qa * qc)) % len(tema["D"])]
        return f"{base}, {d}"
    return base


def info_nivel(nivel: int) -> dict:
    """Tudo o que a interface precisa saber sobre um nível."""
    nivel = max(0, min(nivel, NIVEL_MAX))
    tema = tema_do_nivel(nivel)
    return {
        "nivel": nivel,
        "classe": classe_do_nivel(nivel),
        "titulo": titulo_do_nivel(nivel),
        "tema": tema["nome"],
        "tema_id": tema["id"],
        "emoji": tema["emoji"],
        "cor": tema["cor"],
    }


def proxima_classe(nivel: int) -> dict | None:
    """Próxima mudança de classe (nível em que ela começa) ou None no topo."""
    idx = bisect_right(_CLASSES_MIN, nivel)
    if idx >= len(_CLASSES):
        return None
    nivel_min, nome, tema = _CLASSES[idx]
    return {"nivel": nivel_min, "classe": nome, "tema": tema["nome"], "emoji": tema["emoji"]}


def catalogo() -> list[dict]:
    """Temas com suas classes e faixas de nível (para a tela de classes)."""
    saida = []
    for tema in TEMAS:
        classes = []
        for i, (nivel_min, nome) in enumerate(tema["classes"]):
            fim = tema["classes"][i + 1][0] - 1 if i + 1 < len(tema["classes"]) else tema["max"]
            classes.append({
                "nome": nome,
                "nivel_min": nivel_min,
                "nivel_max": fim,
                "titulo_exemplo": titulo_do_nivel(nivel_min),
            })
        saida.append({
            "id": tema["id"], "nome": tema["nome"], "emoji": tema["emoji"], "cor": tema["cor"],
            "nivel_min": tema["min"], "nivel_max": tema["max"], "classes": classes,
        })
    return saida
