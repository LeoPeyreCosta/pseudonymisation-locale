"""Détection par règles des données personnelles à format connu.

Ces détecteurs sont déterministes, rapides et vérifiables : on les préfère au
modèle de langue dès qu'une donnée a une structure (numéro de sécurité
sociale, IBAN, téléphone, date, adresse…). Les numéros dotés d'une clé de
contrôle (NIR, IBAN) sont validés, ce qui écarte la plupart des faux positifs.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .entites import Entite

#: Espace sans retour à la ligne : une donnée écrite sur une ligne (nom de
#: voie, ville, date) ne doit pas mordre sur la ligne suivante.
_ESP = r"[^\S\r\n]"

# --------------------------------------------------------------------- NIR
# Numéro de sécurité sociale : sexe, année, mois, département (2A/2B pour la
# Corse), commune, rang, puis une clé de deux chiffres (souvent espacés).
_NIR = re.compile(
    r"(?<!\w)"
    r"(?P<corps>[1-478][ .]?\d{2}[ .]?(?:0[1-9]|1[0-2]|[2-9]\d)[ .]?(?:\d{2}|2[AaBb])"
    r"[ .]?\d{3}[ .]?\d{3})"
    r"(?:[ .]?(?P<cle>\d{2}))?"
    r"(?!\w)"
)
_CONTEXTE_NIR = re.compile(
    r"s[ée]curit[ée]\s+sociale|\bNIR\b|\bINSEE\b|\bn°\s*SS\b|\bs[ée]cu\b", re.IGNORECASE
)


def cle_nir_valide(corps: str, cle: str) -> bool:
    """Vérifie la clé d'un NIR : ``97 - (corps mod 97)`` (2A → 19, 2B → 18)."""
    corps = re.sub(r"[ .]", "", corps).upper()
    departement = corps[5:7]
    if departement == "2A":
        corps = corps[:5] + "19" + corps[7:]
    elif departement == "2B":
        corps = corps[:5] + "18" + corps[7:]
    if len(corps) != 13 or not corps.isdigit() or not cle.isdigit():
        return False
    return 97 - int(corps) % 97 == int(cle)


def _detecter_nir(texte: str) -> Iterator[Entite]:
    for m in _NIR.finditer(texte):
        cle = m.group("cle")
        contexte = _CONTEXTE_NIR.search(texte, max(0, m.start() - 80), m.start())
        # Clé valide = quasi-certitude. Sans clé valide, on n'accepte le motif
        # que si le contexte annonce un numéro de sécurité sociale.
        if (cle and cle_nir_valide(m.group("corps"), cle)) or contexte:
            yield Entite(m.start(), m.end(), "NIR", m.group())


# -------------------------------------------------------------------- IBAN
_IBAN = re.compile(
    r"(?<!\w)[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?!\w)"
)


def iban_valide(iban: str) -> bool:
    """Contrôle ISO 13616 : le nombre obtenu en déplaçant les 4 premiers
    caractères à la fin (lettres → 10..35) doit valoir 1 modulo 97."""
    iban = iban.replace(" ", "").upper()
    if not 15 <= len(iban) <= 34 or not iban.isalnum():
        return False
    chiffres = "".join(str(int(c, 36)) for c in iban[4:] + iban[:4])
    return int(chiffres) % 97 == 1


def _detecter_iban(texte: str) -> Iterator[Entite]:
    for m in _IBAN.finditer(texte):
        if iban_valide(m.group()):
            yield Entite(m.start(), m.end(), "IBAN", m.group())


# ---------------------------------------------------- courriel, téléphone
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w-])")
_TELEPHONE = re.compile(
    r"(?<![\w+])(?:\+33[\s.]?|0033[\s.]?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\w)"
)

# ------------------------------------------------------------------- dates
_MOIS = (
    "janvier|février|fevrier|mars|avril|mai|juin|juillet|août|aout|"
    "septembre|octobre|novembre|décembre|decembre"
)
_DATE_CHIFFRES = re.compile(
    r"(?<![\w/.-])(?:0?[1-9]|[12]\d|3[01])(?P<sep>[/.-])(?:0?[1-9]|1[0-2])(?P=sep)"
    r"(?:(?:19|20)\d{2}|\d{2})(?![\w/.-])"
)
# Avec ou sans année : « 9 octobre 2026 », « le 2 novembre ».
_DATE_LETTRES = re.compile(
    rf"(?<!\w)(?:1er|0?[1-9]|[12]\d|3[01]){_ESP}+(?:{_MOIS})"
    rf"(?:{_ESP}+(?:19|20)\d{{2}})?(?!\w)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------- adresses
# Une adresse peut tenir sur deux lignes (voie, puis code postal et ville),
# mais un nom de voie ou de ville ne déborde jamais sur la ligne suivante.
_VOIES = (
    r"(?i:rue|avenue|av\.|boulevard|bd|chemin|impasse|all[ée]e|place|route|quai|cours|"
    r"square|r[ée]sidence|lotissement|lieu-dit|faubourg|passage|sentier|chauss[ée]e|"
    r"esplanade|promenade|voie|cit[ée])"
)
_LIAISON = r"(?:de|du|des|la|le|les|l['’]|d['’]|et|sur|en|aux|au)"
_MOT_PROPRE = r"[A-ZÀ-ÖØ-Þ][\w'’-]*"
_NOM_VOIE = (
    rf"(?:{_LIAISON}{_ESP}*)*{_MOT_PROPRE}"
    rf"(?:{_ESP}+(?:{_LIAISON}{_ESP}*)*{_MOT_PROPRE})*"
)
_ADRESSE_VOIE = re.compile(
    rf"(?<!\w)\d{{1,4}}(?:{_ESP}?(?i:bis|ter|quater))?,?{_ESP}+{_VOIES}{_ESP}+{_NOM_VOIE}"
)
_SEP_VILLE = rf"(?:{_ESP}|-)"
_VILLE = (
    rf"[A-ZÀ-ÖØ-Þ][\w'’]*(?:{_SEP_VILLE}(?:(?:sur|sous|en|lès|les|le|la|de|du|des|aux|au)"
    rf"{_SEP_VILLE}|d['’]|l['’])*[A-ZÀ-ÖØ-Þ][\w'’]*)*"
)
# Code postal : cinq chiffres isolés, pas la fin d'un matricule (« RH-58213 »).
_CODE_POSTAL_VILLE = re.compile(rf"(?<![\w-])\d{{5}}{_ESP}+(?P<ville>{_VILLE})")
# Compléments d'adresse : résidence, immeuble, bâtiment, escalier, appartement,
# chambre (établissement d'hébergement).
_COMPLEMENT = re.compile(
    rf"(?<!\w)(?:"
    rf"(?i:b[âa]timent|b[âa]t\.|escalier|esc\.|appartement|appt\.?|chambre)"
    rf"{_ESP}*(?:n°{_ESP}*)?"
    rf"[A-Z0-9]{{1,4}}(?!\w)"
    rf"|(?i:r[ée]sidence|immeuble|hameau){_ESP}+{_NOM_VOIE}"
    rf")"
)
_ENTRE_ADRESSES = re.compile(r"[\s,]{0,3}")

# ------------------------------------------------------------ identifiants
_IDENTIFIANT = re.compile(
    r"(?i:\b(?:IPP|NIP|RPPS|ADELI|matricule"
    r"|(?:n°|num[ée]ro)\s*(?:de\s+|d['’])?(?:dossier|patient|allocataire|adh[ée]rent|client"
    r"|contrat|s[ée]jour|agent|candidat)"
    # « Fiche de signalement n° SIG-2027-0142 » : un nom de pièce suivi de « n° ».
    r"|(?:dossier|allocataire|s[ée]jour|signalement|demande|r[ée]clamation|fiche|ticket"
    r"|courrier|facture|r[ée]f[ée]rence)\s+n°))"
    # Organisme éventuel entre le libellé et la valeur : « N° allocataire CAF : ».
    r"(?:\s+(?:CAF|MSA|CPAM|URSSAF))?"
    r"\s*[:.]?\s*(?P<valeur>[A-Z0-9][A-Z0-9/-]{3,})"
)

# Le numéro n'est pas toujours collé à son libellé (« ma demande de logement
# social, numéro unique 030 0126 00457 R », « le permis PC 034 172 26 A0045 »),
# et sa valeur peut être écrite en groupes séparés par des espaces.
_VALEUR_GROUPEE = r"[A-Z]{0,4}\d[A-Z0-9]*(?:[ /.-][A-Z0-9]*\d[A-Z0-9]*){0,6}(?:[ -][A-Z]{1,2}(?!\w))?"
_LIBELLE_NUMERO = re.compile(
    rf"(?i:\b(?:n°|no\.|num[ée]ros?|num\.?|r[ée]f(?:[ée]rence)?s?\b\.?))"
    # « numéro unique », « numéro d'allocataire CAF est », « n° de mon permis : ».
    rf"(?:{_ESP}+(?:[a-zà-ÿ]+['’])?[A-Za-zÀ-ÿ]+){{0,5}}?{_ESP}*[:=]?{_ESP}*"
    rf"(?P<valeur>(?:[A-Z]{{1,4}}[ -])?{_VALEUR_GROUPEE})(?!\w)"
)
# Codes d'urbanisme : permis de construire, déclaration préalable, permis
# d'aménager ou de démolir, certificat d'urbanisme, autorisation de travaux,
# suivis du département (sur trois chiffres, ou deux quand l'usager oublie le
# zéro), de la commune, de l'année et d'un numéro d'ordre.
_URBANISME = re.compile(
    r"(?<!\w)(?:PC|DP|PA|PD|CU|AT)[ -]?(?:\d{2,3}|2[AB]\d?)[ -]?\d{3}[ -]?\d{2}[ -]?[A-Z]?\d{4,5}(?:[ -]?M\d{1,2})?(?!\w)"
)
_IMMATRICULATION = re.compile(r"(?<![\w-])[A-HJ-NP-TV-Z]{2}[- ]?\d{3}[- ]?[A-HJ-NP-TV-Z]{2}(?![\w-])")
# Référence reconnue à sa seule forme : lettres et chiffres liés par des
# tirets ou des barres (« FAM-2026-0815 », « 30-MRX-004871 »).
_REFERENCE = re.compile(r"(?<![\w/.-])[A-Z0-9]+(?:[-/][A-Z0-9]+){1,4}(?![\w/-])")
# Numéros qui ne désignent personne : textes de loi, formulaires, normes, lignes.
_NUMERO_PUBLIC = re.compile(
    r"(?i:\b(?:lois?|d[ée]crets?|arr[êe]t[ée]s?|articles?|art\.|ordonnances?|circulaires?|directives?|r[èe]glements?"
    r"|code|cerfa|formulaires?|notices?|d[ée]cisions?|normes?|iso|nf|en|version|lignes?|bus|tram|annexes?"
    r"|alin[ée]as?|chapitres?|pages?)\b)[^.;:\n]{0,25}$"
)
_APRES_QUANTITE = re.compile(r"\s?(?:€|euros?\b|%|m²|m2\b|km\b|kg\b|ans\b|jours?\b|mois\b|heures?\b|h\b)", re.IGNORECASE)

#: Numéros de téléphone nationaux, courts (3919) ou gratuits (0 800…).
_NUMERO_NATIONAL = re.compile(r"(?:3[0-9]\d{2}|1(?:0|1)\d{1,2}|0 ?8\d{2}(?: ?\d{2,3}){2,3})")

# ------------------------------------------------------- champs nominatifs
# Formulaires : « Nom : martineau », « Prénom : kevin ». Le nom déclaré est
# masqué partout où il réapparaît sous la même forme, même sans majuscule.
_CHAMP_NOM = re.compile(
    rf"(?im)^{_ESP}*(?:nom{_ESP}+et{_ESP}+pr[ée]noms?"
    rf"|nom(?:{_ESP}+(?:de{_ESP}+naissance|de{_ESP}+famille|d['’]usage))?"
    rf"|pr[ée]noms?){_ESP}*:{_ESP}*"
    rf"(?P<valeur>[^\W\d_]+(?:[ '’-][^\W\d_]+){{0,3}}){_ESP}*$"
)


def _simple(motif: re.Pattern[str], type_: str):
    def detecter(texte: str) -> Iterator[Entite]:
        for m in motif.finditer(texte):
            yield Entite(m.start(), m.end(), type_, m.group())

    return detecter


def _detecter_identifiants(texte: str) -> Iterator[Entite]:
    for m in _IDENTIFIANT.finditer(texte):
        yield Entite(m.start("valeur"), m.end("valeur"), "IDENTIFIANT", m.group("valeur"))


def _numero_personnel(texte: str, debut: int, fin: int, chiffres_min: int) -> bool:
    """Vrai si ``texte[debut:fin]`` a l'allure d'un numéro de dossier : assez
    de chiffres une fois l'année mise à part, et ni un montant, ni une durée,
    ni le numéro d'un texte officiel ou d'un formulaire."""
    sans_annee = re.sub(r"(?<!\d)(?:19|20)\d{2}(?!\d)", "", texte[debut:fin])
    if sum(c.isdigit() for c in sans_annee) < chiffres_min:
        return False
    if _APRES_QUANTITE.match(texte, fin) or _NUMERO_NATIONAL.fullmatch(texte, debut, fin):
        return False
    return not _NUMERO_PUBLIC.search(texte, max(0, debut - 60), debut)


def _detecter_references(texte: str) -> Iterator[Entite]:
    """Numéros de dossier de forme libre : annoncés par « n° », « numéro » ou
    « référence » à quelques mots près, codes d'urbanisme, plaques, et
    références reconnues à leur seule forme."""
    for motif in (_URBANISME, _IMMATRICULATION):
        for m in motif.finditer(texte):
            yield Entite(m.start(), m.end(), "IDENTIFIANT", m.group())
    for m in _LIBELLE_NUMERO.finditer(texte):
        if _numero_personnel(texte, m.start("valeur"), m.end("valeur"), 4):
            yield Entite(m.start("valeur"), m.end("valeur"), "IDENTIFIANT", m.group("valeur"))
    for m in _REFERENCE.finditer(texte):
        if any(c.isalpha() for c in m.group()) and _numero_personnel(texte, m.start(), m.end(), 3):
            yield Entite(m.start(), m.end(), "IDENTIFIANT", m.group())


def _detecter_adresses(texte: str) -> list[Entite]:
    """Repère voies, compléments et « code postal + ville », puis fusionne les
    morceaux contigus (« bâtiment C, 12 rue des Lilas, 34170 Castelnau-le-Lez »)
    en une seule adresse."""
    morceaux = sorted(
        m.span()
        for motif in (_ADRESSE_VOIE, _COMPLEMENT, _CODE_POSTAL_VILLE)
        for m in motif.finditer(texte)
    )
    fusionnes: list[list[int]] = []
    for debut, fin in morceaux:
        if fusionnes and (
            debut <= fusionnes[-1][1]
            or _ENTRE_ADRESSES.fullmatch(texte[fusionnes[-1][1] : debut])
        ):
            fusionnes[-1][1] = max(fusionnes[-1][1], fin)
        else:
            fusionnes.append([debut, fin])
    return [Entite(d, f, "ADRESSE", texte[d:f]) for d, f in fusionnes]


def _occurrences_exactes(texte: str, forme: str) -> Iterator[re.Match[str]]:
    motif = r"\s+".join(re.escape(mot) for mot in forme.split())
    return re.finditer(rf"(?<!\w){motif}(?!\w)", texte)


def _detecter_villes(texte: str) -> Iterator[Entite]:
    """Une ville qui figure dans une adresse (« 34500 Béziers ») est aussi
    masquée quand elle est citée seule (« Béziers, le 23 octobre »).

    Ces mentions sont marquées « propagation » : elles s'effacent devant une
    détection plus longue du modèle (« CHU de Montpellier »), qu'elles
    couperaient sinon en deux."""
    for ville in {m.group("ville") for m in _CODE_POSTAL_VILLE.finditer(texte)}:
        if len(ville) < 2:  # « 030 0126 00457 R » : la fin d'un numéro, pas une ville
            continue
        for m in _occurrences_exactes(texte, ville):
            yield Entite(m.start(), m.end(), "LIEU", m.group(), "propagation")


def _detecter_champs_nom(texte: str) -> Iterator[Entite]:
    for nom in {m.group("valeur") for m in _CHAMP_NOM.finditer(texte)}:
        for m in _occurrences_exactes(texte, nom):
            yield Entite(m.start(), m.end(), "PERSONNE", m.group())


_DETECTEURS = (
    _detecter_nir,
    _detecter_iban,
    _simple(_EMAIL, "EMAIL"),
    _simple(_TELEPHONE, "TELEPHONE"),
    _simple(_DATE_CHIFFRES, "DATE"),
    _simple(_DATE_LETTRES, "DATE"),
    _detecter_identifiants,
    _detecter_references,
    _detecter_adresses,
    _detecter_villes,
    _detecter_champs_nom,
)


def detecter_par_regles(texte: str) -> list[Entite]:
    """Applique tous les détecteurs par règles. Les chevauchements éventuels
    sont arbitrés plus tard (voir :mod:`pseudonymiseur.fusion`)."""
    entites: list[Entite] = []
    for detecteur in _DETECTEURS:
        entites.extend(detecteur(texte))
    return list(dict.fromkeys(entites))  # un même numéro peut être vu par deux détecteurs
