"""lieux-portage-v1 (Drasah 21/11) — the castle's FIVE illustrated places.

PORTAGE of the diverged branch's `lieux-et-conseil-v1` (vibe/drasah/main,
kingdom_lieux.py), à l'identique : the engaged realm's 🏰 Entrée opens
« Où souhaitez-vous vous rendre ? » — the five doors of the castle
(⚔️ Salle du conseil · 🧱 Remparts · 🏛️ Chambre des comptes · ⛪ Paroisse
· 🏗️ Volière), each opening an ILLUSTRATED window (the 8 PNG of
assets/lieux, uploaded by Drasah 01/11). Tranche 1 = the CONSULTATION
faces (the ROUGE/VERT action cards, the 🎯 Objectifs, the Classement
and the in-place wizards ride tranche 2).

Architecture (the portage rules): the VIEWS are the reference branch's
(faithful labels, illustrations, Sortir-in-red-last), the DATA rides
the NEW engine's seams only — stack.kingdoms (lords/kingdoms/parish),
stack.territories, stack.attacks.technology_state (+ base_ai_level),
stack.config.parish (the palier ladder). The dormant realm's hub is
UNTOUCHED (hors-sas = the chez-soi window stays the Entrée's door);
ONLY an ENGAGED realm routes Entrée here (Drasah 21/11 : « l'ancienne
vue ne doit pas être écrasée — la vue dans le sas réattribue ce
qu'on avait fait auparavant »).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import discord

from .common import (
    KingdomWindowBackButton,
    fmt_paris,
    kingdom_name,
    lord_name,
    open_unique_ephemeral,
    room_key,
    surface,
    wiring,
)

logger = logging.getLogger("kingdom.lieux")

# The deployment-local illustrations (uploaded by Drasah 01/11 — the
# file names on disk are irregular ON PURPOSE, they mirror the upload).
_LIEUX_ASSETS = Path(__file__).resolve().parents[2] / "assets" / "lieux"

_NS = "kingdoms:lieux"
# realm-content-v1 : la vue de cueilleur d'objectifs (Roi-only)
OBJECTIF_SURFACE = "panel:mod:kingdom:lieux:objectif"
CONSEIL_SURFACE = "panel:mod:kingdom:lieux:conseil"

GOLD = discord.Colour(0xE6B800)
TEAL = discord.Colour.dark_teal()
GREEN = discord.Colour.green()

ENTREE_SURFACE = "panel:mod:kingdom:lieux:entree"
CONSEIL_SURFACE = "panel:mod:kingdom:lieux:conseil"
REMPARTS_SURFACE = "panel:mod:kingdom:lieux:remparts"
# classement-vue-v1 (Drasah 26/11, T-C) : la fenêtre Classement du Conseil
CLASSEMENT_SURFACE = "panel:mod:kingdom:lieux:classement"
COMPTES_SURFACE = "panel:mod:kingdom:lieux:comptes"
PAROISSE_SURFACE = "panel:mod:kingdom:lieux:paroisse"
VOLIERE_SURFACE = "panel:mod:kingdom:lieux:voliere"
# vague2-actions-v1 (Drasah 21/11) : les nouvelles fenêtres d'action
PAROISSE_UPGRADE_SURFACE = "panel:mod:kingdom:lieux:paroisse-upgrade"
HIST_SURFACE = "panel:mod:kingdom:lieux:hist"
TRAQUENARD_SURFACE = "panel:mod:kingdom:lieux:traquenard"

# Les étiquettes du registre (portées de la référence, market_tech +
# market_action fusionnés) — l'item inconnu garde sa clé brute.
_HIST_LABELS: dict[str, dict[str, str]] = {
    "fr": {
        "embuscade": "🥷 Embuscade",
        "traquenard": "🪤 Traquenard",
        "contre_espionnage": "👀 Contre-espionnage",
        "sabotage": "🗡️ Sabotage",
        "jeu_d_armes": "⚔️ Jeu d'armes",
        "explorateur": "🧭 Explorateur",
        "corruption": "💰 Corruption",
        "garde_royale": "💂 Garde Royale",
        "patrouille": "👣 Patrouille",
        "mariage_arrange": "💐 Mariage arrangé",
    },
    "en": {
        "embuscade": "🥷 Ambush",
        "traquenard": "🪤 Traquenard",
        "contre_espionnage": "👀 Counter-espionage",
        "sabotage": "🗡️ Sabotage",
        "jeu_d_armes": "⚔️ Arms Mastery",
        "explorateur": "🧭 Explorer",
        "corruption": "💰 Corruption",
        "garde_royale": "💂 Royal Guard",
        "patrouille": "👣 Patrol",
        "mariage_arrange": "💐 Arranged marriage",
    },
}
_HIST_EMOJI: dict[str, str] = {
    "embuscade": "🥷",
    "traquenard": "🪤",
    "contre_espionnage": "👀",
    "sabotage": "🗡️",
    "jeu_d_armes": "⚔️",
    "explorateur": "🧭",
    "corruption": "💰",
    "garde_royale": "💂",
    "patrouille": "👣",
    "mariage_arrange": "💐",
}


def _hist_label(strings: dict[str, str], item: str) -> str:
    return str(_HIST_LABELS.get(_locale_of_catalog(strings), _HIST_LABELS["fr"]).get(item, item))

# The volière bird catalog (voliere-v2 : pigeon / corbeau / faucon).
_BIRD_EMOJI = {"pigeon": "🕊️", "corbeau": "🐦‍⬛", "faucon": "🦅"}


# ---------------------------------------------------------------------------
# The strings — VERBATIM from the reference branch (kingdom_lieux.py +
# kingdom_realm_content.py + kingdom_voliere_panel.py, fr THEN en mirror).
# retrait-chez-soi (Drasah 21/11) : « on n'en a pas besoin » — la
# 6ᵉ porte qui vivait ici a disparu avec les strings qui la portaient.
# ---------------------------------------------------------------------------

LIEUX_STRINGS: dict[str, dict[str, str]] = {
    "fr": {
        "entree_button": "🏰 Entrée",
        "entree_title": "Où souhaitez-vous vous rendre ?",
        "conseil_button": "⚔️ Salle du conseil",
        "remparts_button": "🧱 Remparts",
        "comptes_button": "🏛️ Chambre des comptes",
        "paroisse_button": "⛪ Paroisse",
        "voliere_button": "🏗️ Volière",
        "sortir_button": "🚪 Sortir",
        "not_lord": (
            "Seuls les seigneurs du royaume peuvent entrer dans ses lieux."
        ),
        "no_service": "Le service Kingdom n'est pas câblé.",
        "conseil_title": "⚔️ Salle du conseil — {0}",
        "conseil_intro_l1": (
            "Jetez un coup d'œil aux attaques et défenses de vos seigneurs —"
            " leurs mariages comme leurs verrouillages."
        ),
        "conseil_intro_l2": (
            "Vous pouvez définir vos objectifs pour mieux vous coordonner :"
            " attaque de royaume, map recherchée ou alliance recherchée."
        ),
        "conseil_intro_l3": (
            "Vous pouvez aussi organiser vos explorations ou vos traquenards"
            " depuis cette interface."
        ),
        "conseil_classement": "**Classement** : {0}",
        "conseil_classement_hint": (
            "-# Classement par nombre de territoires — en cas d'égalité :"
            " alliances, puis points technologiques."
        ),
        "conseil_objectifs_title": "🎯 Objectifs",
        "conseil_objectif_kingdom": "⚔️ Royaume à focus : **{0}**",
        "conseil_objectif_map": "🗺️ Territoire recherché : **{0}**",
        "conseil_objectif_alliance": "🤝 Alliance recherchée : **{0}**",
        "conseil_objectifs_none": (
            "Aucun objectif fixé pour le moment — le Roi peut les définir"
            " avec le bouton 🎯 Objectif."
        ),
        "conseil_traquenard_title": "**🪤 Traquenard**",
        "conseil_traquenard_line": (
            "Vous avez affaibli le niveau de l'IA du royaume **{0}** —"
            " actif pendant {1}"
        ),
        "objectif_button": "🎯 Objectif",
        "objectif_king_only": "🎯 Réservé au Roi du royaume.",
        "objectif_picker_title": "🎯 Objectifs du royaume — {0}",
        "objectif_select_kingdom": "⚔️ Royaume à attaquer en priorité",
        "objectif_select_map": "🗺️ Territoire recherché",
        "objectif_select_alliance": "🤝 Alliance souhaitée",
        "objectif_none_label": "🚫 Aucun — ne pas définir",
        "objectif_validate_button": "✅ Valider",
        "objectif_flip_prev": "◀️ Précédent",
        "objectif_flip_next": "▶️ Suivant",
        "objectif_flip_pages": "Page {0}/{1} · {2}",
        "objectif_edit_hint": (
            "-# Chaque menu choisi devient un objectif, affiché à tes"
            " membres — ◀️ Précédent / ▶️ Suivant feuillettent les pages de"
            " la liste, ✅ Valider pour sauvegarder, 🚪 Quitter pour fermer"
            " sans sauvegarder."
        ),
        "objectif_save_failed": "⚠️ Sauvegarde échouée — réessaie dans un instant.",
        "objectif_done_note": "🎯 Objectifs sauvegardés — l'épinglé de Discussions est à jour.",
        "objectif_board_title": "**TES CHOIX** — le tableau se met à jour à chaque pick ; pour modifier, re-choisis dans la liste du slot.",
        "objectif_board_kingdom": "⚔️ Royaume : {0}",
        "objectif_board_map": "🗺️ Territoire : {0}",
        "objectif_board_alliance": "🤝 Alliance : {0}",
        "objectif_board_empty": "« à désigner »",
        "retour_button": "← Retour",
        "conseil_seigneurie_button": "🛡️ Seigneurie",
        "conseil_stats": (
            "**Trésorerie** : {0} ⚙️ · **Territoires** : {1} 🗺️ ·"
            " **Alliances** : {2} 🤝"
        ),
        "patrol_title": "🧱 Remparts — {0}",
        "remparts_ai_level": "🤖 Niveau de votre IA : **{0}/5 {1}**",
        "remparts_patrouille_title": "👣 **Patrouille :**",
        "remparts_patrouille_title_reinforced": "👣 **Patrouilles Renforcées :**",
        "remparts_state_missing": (
            "❌ Vous ne disposez pas de patrouille [{0}/2] —"
            " achat au Marché (2 ⚙️)"
        ),
        "remparts_state_unplaced": (
            "⚠️ Vous disposez d'une patrouille [{0}/2] —"
            " cliquez sur le bouton Patrouille pour la paramétrer"
        ),
        "remparts_state_active": (
            "⏲ Votre patrouille [{0}/2] est bien active entre"
            " {1:02d}h00 et {2:02d}h00"
        ),
        "remparts_garde_title": "💂 **Garde Royal :**",
        "remparts_garde_owned_one": "Vous disposez de {0} garde royal",
        "remparts_garde_owned_many": "Vous disposez de {0} gardes royaux",
        "remparts_garde_owned_none": "Vous ne disposez d'aucun Garde Royal",
        "remparts_guard_line": "✅ {0} — protégée jusqu'à {1}",
        "remparts_guard_stock": "En réserve : {0}",
        # vague2-actions-v1 (Drasah 21/11) : rangée 2 des Remparts
        "remparts_use_jeu": "⚔️ Jeu d'armes",
        "remparts_use_patrouille": "🚨 Patrouille",
        "remparts_use_garde": "💂 Garde royale",
        # remparts-managers-v1 (Drasah 26/11, T-C) : la rangée 1 de la
        # référence — les deux salles de guerre + la face En savoir plus.
        "defense_manager_button": "🛡️ Gestion de la défense",
        "defense_manager_title": "🛡️ Gestion de la défense — attaques contre **{kingdom}**",
        "defense_manager_empty": "🐺 Aucune attaque en cours contre ton royaume.",
        "defense_manager_row": "• **{map}** — aura lieu **{when}** · {state}",
        "defense_manager_defended": "défendue par **{lord}** ✓",
        "defense_manager_waiting": "en attente de défenseur ⏳",
        "defense_manager_not_lord": "❌ Tu n'es pas un seigneur actif d'un royaume.",
        "defense_manager_no_service": "❌ Le service des attaques est indisponible.",
        "cancel_defense_button": "↩️ Retirer ma défense",
        "plan_manager_button": "⚔️ Gestion d'attaque",
        "plan_manager_title": "⚔️ Gestion d'attaque — **{kingdom}**",
        "plan_manager_declared_section": "**⚔️ Attaques déclarées**",
        "plan_manager_planned_section": "**📅 Attaques planifiées**",
        "plan_manager_empty": "Aucune attaque en cours ni planifiée.",
        "plan_manager_declared_row": (
            "• **{map}** (royaume **{kingdom}**) — déclarée par **{lord}** —"
            " aura lieu **{when}**"
        ),
        "plan_manager_planned_row": "• **{map}** — aura lieu **{when}** · {lord} · choix {index}/{total}",
        "plan_choices_line": "·· Choix {n} : **{map}**{active}",
        "plan_active_tag": " ✅",
        "remparts_info_button": "🔎 En savoir plus",
        "remparts_state_button": "✅ Compris",
        "remparts_back_button": "🧱 Remparts",
        "remparts_ai_intro": (
            "🤖 **Bot de défense (IA) :**\n"
            "Si aucun seigneur ne défend votre royaume, votre bot IA prend le"
            " relais de votre défense automatiquement. Vous pouvez augmenter le"
            " niveau de votre IA en l'entraînant via l'achat d'un Jeu d'armes au"
            " Marché ; lorsque votre IA est au niveau max, cela améliore votre"
            " Patrouille (Patrouilles Renforcées, créneaux de 3h)."
        ),
        "remparts_patrouille_intro": (
            "🛡️ **Patrouille :**\n"
            "Permet de vous protéger d'une attaque normale, exceptionnelle et"
            " technologique, sur un créneau de 2h fixe dans une journée — cela"
            " s'applique donc tous les jours de la semaine. Si votre patrouille"
            " est améliorée, le créneau de protection passe à 3h. Limite de 2"
            " patrouilles par royaume, une patrouille est utilisable pour la"
            " durée de toute la saison."
        ),
        "remparts_patrol_window": (
            "🔄 Redéfinition des créneaux : uniquement pendant le Jour du"
            " Seigneur (dimanche 23h30 → lundi 10h00)."
        ),
        "remparts_garde_intro": (
            "💂 **Gardes Royaux :**\n"
            "Permet de protéger un territoire de toute attaque — normale,"
            " exceptionnelle et technologique — pour une durée de 12h. Le"
            " Garde Royal se consomme."
        ),
        # classement-vue-v1 (Drasah 26/11, T-C) : la fenêtre Classement
        "classement_button": "🏆 Classement",
        "classement_title": "🏆 Classement de la saison",
        "classement_line": "{0} {1}. **{2}** — {3} 🗺️ · {4} 🤝",
        "classement_empty": "Aucun royaume à classer pour le moment.",
        "conseil_card_exploration": "🧭 Exploration",
        "conseil_card_traquenard": "🪤 Traquenard",
        "traquenard_select": "Choisissez le royaume à piéger :",
        "traquenard_done": (
            "✅ Traquenard armé contre **{0}** — l'IA affrontée devient "
            "Facile <t:{1}:R>. {2} verrou(s) vivant(s) étendu(s) +2h."
        ),
        "action_error_note": "❌ {0}",
        "paroisse_marry_button": "💍 Se marier",
        "paroisse_upgrade_button": "⛪ Améliorer : {0}",
        "paroisse_upgrade_max": "⛪ Palier maximum atteint",
        "paroisse_upgrade_confirm": "Améliorer la Paroisse vers **{0}** pour **{1}** ⚙️ ?",
        "paroisse_upgrade_ok": "✅ Améliorer",
        "paroisse_upgrade_cancel": "❌ Annuler",
        "paroisse_upgrade_done": "✅ La Paroisse est désormais **{0}**.",
        # paroisse-v2 (Drasah 26/11, T-D) : rangée 2 + En savoir plus
        "paroisse_info_button": "🔎 En savoir plus",
        "paroisse_state_button": "✅ Compris",
        "paroisse_info_intro": (
            "## ⛪ La Paroisse\n"
            "Le mariage scelle une alliance entre un seigneur et une"
            " civilisation : la civilisation rejoint la main du royaume."
            " Un seigneur ne peut avoir qu'UN mariage actif à la fois."
        ),
        "paroisse_info_locks": (
            "🔒 **Verrous mariage :**\n"
            "Un nouveau mariage verrouille le seigneur hors des combats"
            " pour 24h (Chapelle), 12h (Église) ou 6h (Cathédrale) —"
            " doublé pour un mariage royal du Roi."
        ),
        "paroisse_info_offrande": (
            "🎁 **Offrande :**\n"
            "Chaque mariage célébré verse l'offrande du palier au trésor"
            " du royaume (+1 ⚙️ à l'Église, +2 ⚙️ à la Cathédrale). Les"
            " mariages arrangés n'en versent pas."
        ),
        "paroisse_info_sacree": (
            "⛪ **Lieu Sacrée :**\n"
            "Au palier Cathédrale, le Roi peut consacrer un territoire"
            " (3 ⚙️) : un chantier de 72h résiste à toute technologie"
            " adverse. S'il survit, le territoire devient SACRÉ à vie —"
            " immunisé contre tout."
        ),
        "paroisse_arrange_button": "💐 Mariage arrangé ({0})",
        "paroisse_arrange_king_only": "👑 Réservé au Roi du royaume.",
        "paroisse_arrange_no_token": "💐 Aucun jeton de mariage arrangé en réserve.",
        "paroisse_arrange_no_lord": "💐 Aucun seigneur de ton royaume n'est disponible.",
        "paroisse_arrange_lord_intro": "Choisis le seigneur à marier :",
        "paroisse_arrange_civ_intro": "Choisis la civilisation pour **{0}** :",
        "paroisse_arrange_confirm": "💐 Marier **{0}** avec **{1}** ? Le jeton est consommé au scellement.",
        "paroisse_arrange_ok": "✅ Sceller",
        "paroisse_arrange_cancel": "❌ Annuler",
        "paroisse_arrange_done": "✅ **{0}** a épousé **{1}** — l'alliance est scellée, {2} verrouillé 6h.",
        "paroisse_arrange_announce": (
            "💐 **{0}** de **{1}** a scellé une alliance arrangée avec **{2}**."
        ),
        "paroisse_consecrate_button": "⛪ Consacrer",
        "paroisse_consecrate_king_only": "👑 Réservé au Roi du royaume.",
        "paroisse_consecrate_tier": "⛪ La consécration exige le palier Cathédrale.",
        "paroisse_consecrate_none": "⛪ Aucun territoire disponible à la consécration.",
        "paroisse_consecrate_choose": "Choisis le territoire à consacrer :",
        "paroisse_consecrate_done": "✅ **{0}** porte le chantier du Lieu Sacrée — verdict le **{1}**.",
        "paroisse_consecrate_announce": (
            "⛪ **{0}** a consacré **{1}** : le chantier du Lieu Sacrée court 72h."
        ),
        "comptes_use_button": "🚀 Utiliser",
        # objectif-possede-v1 (Drasah 26/11, T-D) : lignes enrichies
        "conseil_objectif_map_defend": "🛡️ Territoire à défendre : **{0}**",
        "conseil_objectif_map_owner_suffix": " *(appartient à {0})*",
        "conseil_objectif_map_unknown": "destination inconnue",
        "conseil_objectif_alliance_marry": "💍 Alliance à consolider : **{0}**",
        "conseil_objectif_alliance_wed_suffix": " *(mariée à {0})*",
        "hist_achats_button": "📜 Historique achats",
        "hist_actions_button": "⚔️ Historique actions",
        "hist_achats_title": "📜 Historique des achats",
        "hist_actions_title": "⚔️ Historique des actions",
        "hist_achats_empty": "Aucun achat pour le moment.",
        "hist_actions_empty": "Aucune carte utilisée pour le moment.",
        "hist_purchase_line": "{0} {1} — {2} · {3} ⚙️ · {4}",
        "hist_action_line": "{0} {1} — {2} · {3}",
        "comptes_title": "🏛️ Chambre des comptes — {0}",
        "paroisse_title": "⛪ Paroisse — {0}",
        "paroisse_tier_line": (
            "Palier : {0} ({1}/{2}) — Offrande 🎁 : +{3} ⚙️ par mariage"
        ),
        "paroisse_stats_line": (
            "💍 Bague : {0} · 💐 Mariage arrangé : {1} · ⚙️ Point Technologie : {2}"
        ),
        # paroisse-v3 (Drasah 26/11) : la présentation de la référence —
        # blocs titrés « Notre {palier} » et « Les Fidèles du Royaume ».
        "paroisse_household_palier": "🙏 Notre {0}",
        "paroisse_unknown_palier": "Chapelle",
        "paroisse_household": "💒 Les Fidèles du Royaume",
        "paroisse_household_none": "Aucun fidèle pour le moment.",
        "paroisse_married_locked": "💍 {0} — {1} · 🔒 verrou jusqu'à <t:{2}:R>",
        "paroisse_married_free": "💍 {0} — {1} · ✅ verrou levé",
        "paroisse_royal_locked": "💍 {0} — 👑 {1} · 🔒 verrou jusqu'à <t:{2}:R>",
        "paroisse_royal_free": "💍 {0} — 👑 {1} · ✅ verrou levé",
        "paroisse_bachelor": "🎖️ {0} — célibataire · prêt à se marier 💍",
        "paroisse_queen_word": "Reine",
        "paroisse_chantier_line": (
            "⏳ Lieu Sacrée en chantier sur **{0}** — verdict <t:{1}:R>"
        ),
        "paroisse_sacred_line": (
            "⛪ Lieu Sacrée SACRÉ sur **{0}** — inattaquable jusqu'à la fin de la saison"
        ),
        # requested by marry._princess_label — the paroisse surfaces (the
        # household badges AND the 💐 wizard) pass THIS catalog, and the
        # Affaire 36 wizard shipped without it (a silent KeyError).
        "church_marry_princess": "Princesse {0}",
        "voliere_title": "# 🪶 Volière de {kingdom}",
        "voliere_line": (
            "Gratuite dès l'Âge Féodal — cooldowns partagés par tout le royaume."
        ),
        "bird_ready": "🪶 **{bird}** — sur son perchoir, prêt",
        "bird_flying": "🕊️ **{bird}** — en vol, retour <t:{ts}:R>",
        "voliere_corbeau": "**Corbeau**",
        "voliere_faucon": "**Faucon**",
        "voliere_pigeon": "**Pigeon**",
        "ai_levels": (
            "Très facile|Standard|Intermédiaire|Difficile|Plus difficile|Expert"
        ),
    },
    "en": {
        "entree_button": "🏰 Entrance",
        "entree_title": "Where would you like to go?",
        "conseil_button": "⚔️ Council room",
        "remparts_button": "🧱 Ramparts",
        "comptes_button": "🏛️ Chamber of accounts",
        "paroisse_button": "⛪ Parish",
        "voliere_button": "🏗️ Aviary",
        "sortir_button": "🚪 Leave",
        "not_lord": (
            "Only the lords of this kingdom may enter its places."
        ),
        "no_service": "The Kingdom service is not wired.",
        "conseil_title": "⚔️ Council room — {0}",
        "conseil_intro_l1": (
            "Keep an eye on your lords' attacks and defenses — their"
            " marriages as well as their locks."
        ),
        "conseil_intro_l2": (
            "You may set your objectives to coordinate better: a kingdom"
            " to strike, a map you seek or an alliance you covet."
        ),
        "conseil_intro_l3": (
            "You can also organise your explorations or your traps from"
            " this interface."
        ),
        "conseil_classement": "**Rank** : {0}",
        "conseil_classement_hint": (
            "-# Ranked by territories — ties broken by alliances, then"
            " technology points."
        ),
        "conseil_objectifs_title": "🎯 Objectives",
        "conseil_objectif_kingdom": "⚔️ Kingdom to focus : **{0}**",
        "conseil_objectif_map": "🗺️ Territory sought : **{0}**",
        "conseil_objectif_alliance": "🤝 Alliance wanted : **{0}**",
        "conseil_objectifs_none": (
            "No objective set yet — the King may define them with the"
            " 🎯 Objective button."
        ),
        "conseil_traquenard_title": "**🪤 Trap**",
        "conseil_traquenard_line": (
            "You weakened the AI level of the kingdom **{0}** — active"
            " for {1}"
        ),
        "objectif_button": "🎯 Objectives",
        "objectif_king_only": "🎯 Reserved to the King of the realm.",
        "objectif_picker_title": "🎯 Kingdom objectives — {0}",
        "objectif_select_kingdom": "⚔️ Kingdom to strike first",
        "objectif_select_map": "🗺️ Territory you seek",
        "objectif_select_alliance": "🤝 Alliance you covet",
        "objectif_none_label": "🚫 None — leave undefined",
        "objectif_validate_button": "✅ Apply",
        "objectif_flip_prev": "◀️ Previous",
        "objectif_flip_next": "▶️ Next",
        "objectif_flip_pages": "Page {0}/{1} · {2}",
        "objectif_edit_hint": (
            "-# Every menu picked becomes an objective, shown to your"
            " members — ◀️ Previous / ▶️ Next flip the list pages,"
            " ✅ Apply to save, 🚪 Leave to close without saving."
        ),
        "objectif_save_failed": "⚠️ Save failed — try again in a moment.",
        "objectif_done_note": "🎯 Objectives saved — the Discussions recap is fresh.",
        "objectif_board_title": "**YOUR PICKS** — the board updates on every pick; to change one, re-pick in its list.",
        "objectif_board_kingdom": "⚔️ Kingdom: {0}",
        "objectif_board_map": "🗺️ Territory: {0}",
        "objectif_board_alliance": "🤝 Alliance: {0}",
        "objectif_board_empty": "“to be designated”",
        "retour_button": "← Back",
        "conseil_seigneurie_button": "🛡️ Lordship",
        "conseil_stats": (
            "**Treasury** : {0} ⚙️ · **Territories** : {1} 🗺️ ·"
            " **Alliances** : {2} 🤝"
        ),
        "patrol_title": "🧱 Ramparts — {0}",
        "remparts_ai_level": "🤖 Your AI level: **{0}/5 {1}**",
        "remparts_patrouille_title": "👣 **Patrol:**",
        "remparts_patrouille_title_reinforced": "👣 **Reinforced Patrols:**",
        "remparts_state_missing": (
            "❌ You have no patrol [{0}/2] — purchase one at the"
            " Market (2 ⚙️)"
        ),
        "remparts_state_unplaced": (
            "⚠️ You own a patrol [{0}/2] — click the Patrol button"
            " to configure it"
        ),
        "remparts_state_active": (
            "⏲ Your patrol [{0}/2] is active between {1:02d}:00"
            " and {2:02d}:00"
        ),
        "remparts_garde_title": "💂 **Royal Guard:**",
        "remparts_garde_owned_one": "You own {0} Royal Guard",
        "remparts_garde_owned_many": "You own {0} Royal Guards",
        "remparts_garde_owned_none": "You do not own any Royal Guard",
        "remparts_guard_line": "✅ {0} — shielded until {1}",
        "remparts_guard_stock": "In reserve: {0}",
        # vague2-actions-v1 (Drasah 21/11): the Remparts action row 2
        "remparts_use_jeu": "⚔️ Arms Mastery",
        "remparts_use_patrouille": "🚨 Patrol",
        "remparts_use_garde": "💂 Royal Guard",
        "defense_manager_button": "🛡️ Defense management",
        "defense_manager_title": "🛡️ Defense management — attacks against **{kingdom}**",
        "defense_manager_empty": "🐺 No ongoing attack against your kingdom.",
        "defense_manager_row": "• **{map}** — due **{when}** · {state}",
        "defense_manager_defended": "defended by **{lord}** ✓",
        "defense_manager_waiting": "waiting for a defender ⏳",
        "defense_manager_not_lord": "❌ You are not an active lord of a kingdom.",
        "defense_manager_no_service": "❌ The attacks service is unavailable.",
        "cancel_defense_button": "↩️ Withdraw my defense",
        "plan_manager_button": "⚔️ Attack management",
        "plan_manager_title": "⚔️ Attack management — **{kingdom}**",
        "plan_manager_declared_section": "**⚔️ Declared attacks**",
        "plan_manager_planned_section": "**📅 Planned attacks**",
        "plan_manager_empty": "No ongoing or planned attack.",
        "plan_manager_declared_row": (
            "• **{map}** (kingdom **{kingdom}**) — declared by **{lord}** —"
            " due **{when}**"
        ),
        "plan_manager_planned_row": "• **{map}** — due **{when}** · {lord} · choice {index}/{total}",
        "plan_choices_line": "·· Choice {n}: **{map}**{active}",
        "plan_active_tag": " ✅",
        "remparts_info_button": "🔎 Learn more",
        "remparts_state_button": "✅ Got it",
        "remparts_back_button": "🧱 Ramparts",
        "remparts_ai_intro": (
            "🤖 **Defense bot (AI):**\n"
            "If no lord defends your kingdom, your AI bot automatically takes"
            " over your defense. You can raise your AI's level by training it —"
            " buy a Set of Arms at the Market; once your AI reaches its max"
            " level, it improves your Patrol (Reinforced Patrols, 3h slots)."
        ),
        "remparts_patrouille_intro": (
            "🛡️ **Patrol:**\n"
            "Shields your kingdom from a normal, exceptional and technological"
            " attack on a fixed 2h slot each day — every day of the week. An"
            " improved patrol widens the protection slot to 3h. Limit of 2"
            " patrols per kingdom, usable for the whole season."
        ),
        "remparts_patrol_window": (
            "🔄 Window redefinition: only during the Lord's Day"
            " (Sunday 23:30 → Monday 10:00)."
        ),
        "remparts_garde_intro": (
            "💂 **Royal Guards:**\n"
            "Shields one territory from every attack — normal, exceptional"
            " and technological — for 12 hours. The Royal Guard is consumed."
        ),
        "classement_button": "🏆 Ranking",
        "classement_title": "🏆 Season ranking",
        "classement_line": "{0} {1}. **{2}** — {3} 🗺️ · {4} 🤝",
        "classement_empty": "No kingdom to rank yet.",
        "conseil_card_exploration": "🧭 Exploration",
        "conseil_card_traquenard": "🪤 Traquenard",
        "traquenard_select": "Pick the kingdom to trap:",
        "traquenard_done": (
            "✅ Traquenard armed against **{0}** — the AI faced turns "
            "Easy <t:{1}:R>. {2} living lock(s) extended +2h."
        ),
        "action_error_note": "❌ {0}",
        "paroisse_marry_button": "💍 Get married",
        "paroisse_upgrade_button": "⛪ Upgrade: {0}",
        "paroisse_upgrade_max": "⛪ Top tier reached",
        "paroisse_upgrade_confirm": "Upgrade the Parish to **{0}** for **{1}** ⚙️?",
        "paroisse_upgrade_ok": "✅ Upgrade",
        "paroisse_upgrade_cancel": "❌ Cancel",
        "paroisse_upgrade_done": "✅ The Parish now stands at **{0}**.",
        # paroisse-v2 (Drasah 26/11, T-D) : rangée 2 + En savoir plus
        "paroisse_info_button": "🔎 Learn more",
        "paroisse_state_button": "✅ Got it",
        "paroisse_info_intro": (
            "## ⛪ The Parish\n"
            "A wedding seals an alliance between a lord and a"
            " civilization: the civilization joins the kingdom's hand."
            " A lord may hold only ONE active marriage."
        ),
        "paroisse_info_locks": (
            "🔒 **Marriage locks:**\n"
            "A fresh marriage locks the lord out of combat for 24h"
            " (Chapel), 12h (Church) or 6h (Cathedral) — doubled for the"
            " King's royal wedding."
        ),
        "paroisse_info_offrande": (
            "🎁 **Offering:**\n"
            "Every celebrated wedding pays the tier's offering to the"
            " kingdom treasury (+1 ⚙️ at Church, +2 ⚙️ at Cathedral)."
            " Arranged marriages pay none."
        ),
        "paroisse_info_sacree": (
            "⛪ **Sacred Place:**\n"
            "At the Cathedral tier the King may consecrate a territory"
            " (3 ⚙️): a 72h chantier resists every adverse technology."
            " If it survives, the territory stays SACRED forever —"
            " immune to everything."
        ),
        "paroisse_arrange_button": "💐 Arranged marriage ({0})",
        "paroisse_arrange_king_only": "👑 Reserved to the King of the realm.",
        "paroisse_arrange_no_token": "💐 No arranged-marriage token in reserve.",
        "paroisse_arrange_no_lord": "💐 No lord of your kingdom is available.",
        "paroisse_arrange_lord_intro": "Choose the lord to wed:",
        "paroisse_arrange_civ_intro": "Choose the civilization for **{0}**:",
        "paroisse_arrange_confirm": "💐 Wed **{0}** to **{1}**? The token is spent on sealing.",
        "paroisse_arrange_ok": "✅ Seal",
        "paroisse_arrange_cancel": "❌ Cancel",
        "paroisse_arrange_done": "✅ **{0}** wed **{1}** — the alliance is sealed, {2} locked 6h.",
        "paroisse_arrange_announce": (
            "💐 **{0}** of **{1}** sealed an arranged alliance with **{2}**."
        ),
        "paroisse_consecrate_button": "⛪ Consecrate",
        "paroisse_consecrate_king_only": "👑 Reserved to the King of the realm.",
        "paroisse_consecrate_tier": "⛪ Consecration requires the Cathedral tier.",
        "paroisse_consecrate_none": "⛪ No territory available for consecration.",
        "paroisse_consecrate_choose": "Choose the territory to consecrate:",
        "paroisse_consecrate_done": "✅ **{0}** carries the Sacred Place chantier — verdict on **{1}**.",
        "paroisse_consecrate_announce": (
            "⛪ **{0}** consecrated **{1}**: the Sacred Place chantier runs 72h."
        ),
        "comptes_use_button": "🚀 Use",
        # objectif-possede-v1 (Drasah 26/11, T-D) : enriched lines
        "conseil_objectif_map_defend": "🛡️ Territory to defend : **{0}**",
        "conseil_objectif_map_owner_suffix": " *(held by {0})*",
        "conseil_objectif_map_unknown": "unknown destination",
        "conseil_objectif_alliance_marry": "💍 Alliance to secure : **{0}**",
        "conseil_objectif_alliance_wed_suffix": " *(wed to {0})*",
        "hist_achats_button": "📜 Purchase history",
        "hist_actions_button": "⚔️ Action history",
        "hist_achats_title": "📜 Purchase history",
        "hist_actions_title": "⚔️ Action history",
        "hist_achats_empty": "No purchase yet.",
        "hist_actions_empty": "No card used yet.",
        "hist_purchase_line": "{0} {1} — {2} · {3} ⚙️ · {4}",
        "hist_action_line": "{0} {1} — {2} · {3}",
        "comptes_title": "🏛️ Chamber of accounts — {0}",
        "paroisse_title": "⛪ Parish — {0}",
        "paroisse_tier_line": (
            "Tier: {0} ({1}/{2}) — Offering 🎁: +{3} ⚙️ per marriage"
        ),
        "paroisse_stats_line": (
            "💍 Ring: {0} · 💐 Arranged marriage: {1} · ⚙️ Tech Point: {2}"
        ),
        "paroisse_household_palier": "🙏 Our {0}",
        "paroisse_unknown_palier": "Chapel",
        "paroisse_household": "💒 The Faithful of the Kingdom",
        "paroisse_household_none": "No faithful member for now.",
        "paroisse_married_locked": "💍 {0} — {1} · 🔒 locked until <t:{2}:R>",
        "paroisse_married_free": "💍 {0} — {1} · ✅ lock lifted",
        "paroisse_royal_locked": "💍 {0} — 👑 {1} · 🔒 locked until <t:{2}:R>",
        "paroisse_royal_free": "💍 {0} — 👑 {1} · ✅ lock lifted",
        "paroisse_bachelor": "🎖️ {0} — single · ready to marry 💍",
        "paroisse_queen_word": "Queen",
        "paroisse_chantier_line": (
            "⏳ Holy Site under construction on **{0}** — verdict <t:{1}:R>"
        ),
        "paroisse_sacred_line": (
            "⛪ Holy Site SACRED on **{0}** — unassailable until the end of the season"
        ),
        "church_marry_princess": "Princess {0}",
        "voliere_title": "# 🪶 Aviary of {kingdom}",
        "voliere_line": (
            "Free from the Feudal Age — cooldowns shared by the whole kingdom."
        ),
        "bird_ready": "🪶 **{bird}** — on its perch, ready",
        "bird_flying": "🕊️ **{bird}** — flying, back <t:{ts}:R>",
        "voliere_corbeau": "**Corbeau**",
        "voliere_faucon": "**Faucon**",
        "voliere_pigeon": "**Pigeon**",
        "ai_levels": (
            "Very easy|Standard|Intermediate|Hard|Harder|Expert"
        ),
    },
}


def lieux_strings(locale: Any) -> dict[str, str]:
    """The lieux catalog (fr default, like every mod surface)."""
    raw = getattr(locale, "value", locale) or "fr"
    text = str(raw)
    return LIEUX_STRINGS["fr"] if text.lower().startswith("fr") else LIEUX_STRINGS["en"]


def _locale_of(interaction: discord.Interaction) -> str:
    return str(getattr(interaction, "locale", "fr") or "fr")


# ---------------------------------------------------------------------------
# The illustrations (deployment-local files — best-effort, never a raise)
# ---------------------------------------------------------------------------


def _lieu_file(filename_on_disk: str, filename: str) -> discord.File | None:
    """Best-effort illustration of one lieu (deployment-local asset)."""
    try:
        path = _LIEUX_ASSETS / filename_on_disk
        if not path.is_file():
            logger.warning("kingdom lieux: illustration %s missing", filename_on_disk)
            return None
        return discord.File(path, filename=filename, spoiler=False)
    except Exception:
        logger.warning("kingdom lieux: illustration %s read failed", filename_on_disk, exc_info=True)
        return None


def _lieu_files(filename_on_disk: str, filename: str) -> list[discord.File]:
    file = _lieu_file(filename_on_disk, filename)
    return [file] if file is not None else []


def _bird_label(strings: dict[str, str], bird: str) -> str:
    key = f"voliere_{bird}"
    if key in strings:
        return str(strings[key])
    emoji = _BIRD_EMOJI.get(bird, "🪶")
    return f"{emoji} **{bird}**"


# ---------------------------------------------------------------------------
# The window template — illustration on top, the panel under (the
# reference branch's _panel_view_with_buttons, ports-2 layout face).
# ---------------------------------------------------------------------------


def _lieu_window(
    strings: dict[str, str],
    view_id: str,
    accent: discord.Colour,
    title: str,
    body: str,
    media: str | None,
    rows: list[list[discord.ui.Item[Any]]] | None = None,
    card_media: str | None = None,
    extra_items: list[discord.ui.Item[discord.ui.LayoutView]] | None = None,
) -> discord.ui.LayoutView:
    """One lieu window : illustration TOP, the panel under, Sortir last.

    ``card_media`` (comptes-cv2-v1, T-D) : la galerie de carte révélée
    vit DANS le container sous le corps — l'illustration de tête reste
    seule en haut (Drasah : jamais côte à côte).

    ``extra_items`` (voliere-espaces-v2, Drasah 28/11) : une SECTION
    additionnelle rendue dans le MÊME container, sous les rangées —
    la fenêtre reste le contexte, la section s'ouvre en dessous.
    """
    blocks: list[discord.ui.Item[discord.ui.LayoutView]] = []
    if media:
        blocks.append(discord.ui.MediaGallery(discord.MediaGalleryItem(media)))
    container_items: list[discord.ui.Item[discord.ui.LayoutView]] = [
        discord.ui.TextDisplay(f"# {title}"),
        discord.ui.Separator(),
        discord.ui.TextDisplay(body),
    ]
    if card_media:
        container_items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(card_media)))
    for row in rows or []:
        if row:
            container_items.append(discord.ui.ActionRow(*row))
    if extra_items:
        container_items.append(discord.ui.Separator())
        container_items.extend(extra_items)
    blocks.append(discord.ui.Container(*container_items, accent_colour=accent))
    return surface(view_id, *blocks)


def _sortir_item(strings: dict[str, str]) -> discord.ui.Button:
    return _lieu_item(strings, "sortir", discord.ButtonStyle.danger)


def _lieu_item(
    strings: dict[str, str], kind: str, style: discord.ButtonStyle, label: str | None = None
) -> discord.ui.Button:
    """A plain wire button — every lieux door is restart-proof BELOW."""
    return discord.ui.Button(
        label=str(label or strings[f"{kind}_button"])[:80],
        custom_id=f"{_NS}:{kind}",
        style=style,
    )


# ---------------------------------------------------------------------------
# The engine reads (the NEW seams only — lords, kingdoms, technology,
# territories, the parish ladder : stack.kingdoms/.attacks/.territories/.config)
# ---------------------------------------------------------------------------


async def _lord_kingdom_of(
    interaction: discord.Interaction, strings: dict[str, str]
) -> tuple[Any, Any, Any] | tuple[None, None, Any]:
    """Resolve the clicker's lord + kingdom + stack (None,None,stack on miss).

    lieux-portage-v1-hotfix (Drasah 21/11) : le resolveur lit le SEAM
    CANONIQUE du mod — ``lord_of`` (l'admin sans fiche pilote le Roi du
    royaume de test, la règle kingdom-test-v1 portée de la référence).
    Le portage initial lisait ``lord.player_id``, un champ que le moteur
    n'a JAMAIS eu (un seigneur EST son id) → le Roi d'un royaume accepté
    était lu « pas seigneur » (le cas Blanc). ailleurs-vision : le lieu
    montre TOUJOURS le royaume DU CLIQUEUR (l'ancienne branche, jamais
    le hub cliqué) — strict en saison normale, arbitré 21/11.
    """
    from .common import kingdom_by_id, lord_of

    stack = wiring()
    kingdoms = getattr(stack, "kingdoms", None)
    if kingdoms is None:
        await open_unique_ephemeral(interaction, content=strings["no_service"])
        return (None, None, stack)
    user_id = str(getattr(interaction.user, "id", ""))
    lord = await lord_of(kingdoms, user_id, interaction)
    lord = None if lord is None or bool(getattr(lord, "left", False)) else lord
    if lord is None:
        await open_unique_ephemeral(interaction, content=strings["not_lord"])
        return (None, None, stack)
    kingdom = await kingdom_by_id(kingdoms, getattr(lord, "kingdom_id", None))
    if kingdom is None:
        await open_unique_ephemeral(interaction, content=strings["not_lord"])
        return (None, None, stack)
    return (lord, kingdom, stack)


async def _gather_state(stack: Any, kingdom: Any) -> dict[str, Any]:
    """The consultation data (defensive — a missing seam reads empty)."""
    kid = str(getattr(kingdom, "id", ""))
    state: dict[str, Any] = {"wallet": int(getattr(kingdom, "tech_points_bank", 0) or 0)}
    try:
        attacks = getattr(stack, "attacks", None)
        technology = await attacks.technology_state(kid) if attacks is not None else None
        state["purchases"] = dict(getattr(technology, "purchases", {}) or {})
        state["base_ai"] = await attacks.base_ai_level() if attacks is not None else 0
    except Exception:
        state["purchases"] = {}
        state["base_ai"] = 0
    try:
        territories = getattr(stack, "territories", None)
        owned = []
        if territories is not None:
            for territory in await territories.territories():
                if str(getattr(territory, "owner_kingdom_id", "")) == kid:
                    owned.append(territory)
        state["territories"] = owned
    except Exception:
        state["territories"] = []
    return state


def _ai_display(strings: dict[str, str], state: dict[str, Any], kingdom: Any) -> tuple[int, str]:
    """The motor scale IS Drasah's scale (base 0 — fifths to Expert)."""
    import time as _time

    purchases = state.get("purchases") or {}
    level = 0
    try:
        level = min(5, int(state.get("base_ai", 0) or 0) + int(purchases.get("jeu_d_armes", 0) or 0))
        until = int(getattr(kingdom, "traquenard_until", 0) or 0) if getattr(kingdom, "traquenard_until", None) else 0
        if until and until > int(_time.time()):
            level = 0  # the Traquenard window forces the weakened state
    except Exception:
        level = 0
    names = str(strings.get("ai_levels", "") or "").split("|")
    name = names[level].strip() if 0 <= level < len(names) else str(level)
    return level, name


# ---------------------------------------------------------------------------
# The five doors + the two traveling buttons (restart-proof DynamicItems)
# ---------------------------------------------------------------------------


def _lieu_button_class(kind: str, style: discord.ButtonStyle):
    class _Button(
        discord.ui.DynamicItem[discord.ui.Button[Any]], template=rf"{_NS}:{kind}"
    ):
        """One restart-proof hub door of the Entrée chooser."""

        def __init__(self, label: str) -> None:
            super().__init__(
                discord.ui.Button(
                    label=str(label)[:80],
                    custom_id=f"{_NS}:{kind}",
                    style=style,
                )
            )

        @classmethod
        async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
            return cls(lieux_strings(_locale_of(interaction))[f"{kind}_button"])

        async def callback(self, interaction: discord.Interaction) -> None:
            await _open_lieu(interaction, kind)

    _Button.__name__ = f"Lieux{kind.capitalize()}Button"
    _Button.__qualname__ = _Button.__name__
    return _Button


LieuxConseilButton = _lieu_button_class("conseil", discord.ButtonStyle.secondary)
LieuxRempartsButton = _lieu_button_class("remparts", discord.ButtonStyle.secondary)
LieuxComptesButton = _lieu_button_class("comptes", discord.ButtonStyle.secondary)
LieuxParoisseButton = _lieu_button_class("paroisse", discord.ButtonStyle.secondary)
LieuxVoliereButton = _lieu_button_class("voliere", discord.ButtonStyle.secondary)


class LieuxEntreeButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]], template=rf"{_NS}:entree"
):
    """The 🏰 Entrée door — opens the chooser (the ENGAGED realm's hub)."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80], custom_id=f"{_NS}:entree", style=discord.ButtonStyle.primary
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
        return cls(lieux_strings(_locale_of(interaction))["entree_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await open_entree(interaction)


class LieuxSortirButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]], template=rf"{_NS}:sortir"
):
    """The red 🚪 Sortir of every lieu — walks back to the Entrée chooser."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80], custom_id=f"{_NS}:sortir", style=discord.ButtonStyle.danger
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
        return cls(lieux_strings(_locale_of(interaction))["sortir_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await open_entree(interaction)


def lieux_dynamic_items() -> tuple:
    """Every restart-proof DynamicItem of the lieux surfaces."""
    return (
        LieuxEntreeButton,
        LieuxConseilButton,
        LieuxRempartsButton,
        LieuxComptesButton,
        LieuxParoisseButton,
        LieuxVoliereButton,
        LieuxSortirButton,
        LieuxSeigneurieButton,
        LieuxObjectifButton,
        LieuxObjectifSelect,
        LieuxObjectifModifyButton,
        LieuxObjectifFlip,
        LieuxObjectifValidateButton,
        LieuxRetourButton,
        # vague2-actions-v1 (Drasah 21/11)
        LieuxRempartsUseButton,
        # remparts-managers-v1 / classement-vue-v1 (Drasah 26/11, T-C)
        LieuxRempartsManagerButton,
        LieuxRempartsInfoButton,
        LieuxRempartsStateButton,
        LieuxRempartsBackButton,
        LieuxCancelDefenseButton,
        LieuxClassementButton,
        LieuxExplorationButton,
        LieuxTraquenardButton,
        LieuxTraquenardSelect,
        LieuxParoisseUpgradeButton,
        LieuxParoisseUpgradeOkButton,
        LieuxParoisseUpgradeCancelButton,
        # paroisse-v2 / comptes-cv2 (Drasah 26/11, T-D)
        LieuxParoisseInfoButton,
        LieuxParoisseStateButton,
        LieuxParoisseArrangeButton,
        LieuxParoisseConsecrateButton,
        LieuxConsecrateSelect,
        LieuxComptesCardButton,
        LieuxComptesUseButton,
        LieuxHistButton,
    )


# ---------------------------------------------------------------------------
# The Entrée chooser — « Où souhaitez-vous vous rendre ? »
# ---------------------------------------------------------------------------


def entree_view(strings: dict[str, str]) -> discord.ui.LayoutView:
    """The ephemeral chooser behind 🏰 Entrée — the five doors in one
    ActionRow (the reference branch's entree_view). retrait-chez-soi
    (Drasah 21/11) : « on n'en a pas besoin » — la 6ᵉ porte disparaît."""
    row: Any = discord.ui.ActionRow(
        LieuxConseilButton(strings["conseil_button"]).item,
        LieuxRempartsButton(strings["remparts_button"]).item,
        LieuxComptesButton(strings["comptes_button"]).item,
        LieuxParoisseButton(strings["paroisse_button"]).item,
        LieuxVoliereButton(strings["voliere_button"]).item,
    )
    return surface(
        ENTREE_SURFACE,
        discord.ui.Container(
            discord.ui.TextDisplay(f"## {strings['entree_title']}"),
            discord.ui.Separator(),
            row,
            accent_colour=GOLD,
        ),
    )


async def open_entree(interaction: discord.Interaction) -> None:
    """Open the Entrée chooser as the clicker's single ephemeral window."""
    strings = lieux_strings(_locale_of(interaction))
    lord, kingdom, stack = await _lord_kingdom_of(interaction, strings)
    if lord is None or kingdom is None:
        return
    await open_unique_ephemeral(interaction, view=entree_view(strings))


async def _shell_of(stack: Any, user_id: str) -> Any:
    """Best-effort — the clicker's realm shell (None when unreadable)."""
    try:
        realms = getattr(stack, "realms", None)
        if realms is None:
            return None
        return await realms.realm_of_member(user_id)
    except Exception:
        return None


async def _open_lieu(interaction: discord.Interaction, kind: str) -> None:
    """Open one lieu as the clicker's single ephemeral window."""
    msg = getattr(interaction, "message", None)
    ephemeral_source = bool(getattr(getattr(msg, "flags", None), "ephemeral", False))
    await interaction.response.defer(ephemeral=True)
    strings = lieux_strings(_locale_of(interaction))
    lord, kingdom, stack = await _lord_kingdom_of(interaction, strings)
    if lord is None or kingdom is None:
        return
    try:
        state = await _gather_state(stack, kingdom)
        if kind == "conseil":
            view, files = await _conseil_window(interaction, strings, lord, kingdom, state)
        elif kind == "remparts":
            view, files = _remparts_window(strings, kingdom, state)
        elif kind == "comptes":
            view, files = await _comptes_window(strings, kingdom, state)
        elif kind == "paroisse":
            view, files = await _paroisse_window(strings, kingdom, state)
        else:  # voliere
            view, files = await _voliere_window(strings, kingdom, _locale_of(interaction))
    except Exception:
        logger.warning("kingdom lieux: the %s window failed", kind, exc_info=True)
        from .realms import realm_strings as _rs

        await open_unique_ephemeral(interaction, content=str(_rs(interaction)["realm_error_note"]))
        return
    if ephemeral_source:
        await interaction.edit_original_response(
            content=None,
            attachments=files or [],
            view=view,
        )
    else:
        await open_unique_ephemeral(interaction, view=view, files=files or None)


# ---------------------------------------------------------------------------
# ⚔️ Salle du conseil — the FULL sheet (realm-content-v1, Drasah 21/11) :
# intro 3 lignes + Classement (médaille + rang) + stats + 🎯 Objectifs
# (les lignes du Roi) + le statut Traquenard live. Bouton 🎯 Objectif
# ROUGE pour tout le monde hors le Roi (vert pour lui, jamais caché) ;
# cartes Exploration/Traquenard + actions Remparts/Paroisse/Comptes =
# Vague 2 (actions de jeu), PAS cette vague.
# ---------------------------------------------------------------------------

_RANK_MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def _rank_medal(rank: int) -> str:
    rank = int(rank or 0)
    return _RANK_MEDALS.get(rank, "🏰" if rank >= 4 else "")


async def _classement_rows(stack: Any) -> list[tuple[Any, int, int]]:
    """The ranking rows — territories desc, ties by alliances then tech."""
    kingdoms = getattr(stack, "kingdoms", None)
    if kingdoms is None:
        return []
    try:
        items = [k for k in await kingdoms.kingdoms() if not getattr(k, "is_gaia", False)]
        counts = {str(k.id): 0 for k in items}
        territories = getattr(stack, "territories", None)
        if territories is not None:
            for territory in await territories.territories():
                owner = str(getattr(territory, "owner_kingdom_id", ""))
                if owner in counts:
                    counts[owner] += 1
        rows = [(k, counts[str(k.id)], len(getattr(k, "civilizations", []) or [])) for k in items]
        rows.sort(key=lambda row: (-row[1], -row[2], -int(getattr(row[0], "tech_points_bank", 0) or 0)))
        return rows
    except Exception:  # noqa: BLE001
        logger.warning("kingdom lieux: classement rows failed", exc_info=True)
        return []


async def _conseil_rank(stack: Any, kingdom: Any) -> tuple[int, int]:
    rows = await _classement_rows(stack)
    if not rows:
        return (0, 0)
    ids = [str(getattr(row[0], "id", "")) for row in rows]
    kid = str(getattr(kingdom, "id", ""))
    if kid not in ids:
        return (0, len(ids))
    return (ids.index(kid) + 1, len(ids))


async def _traquenard_status_lines(
    strings: dict[str, str], stack: Any, kingdom: Any
) -> list[str]:
    """traquenard-echelle-v1 (porté) : le statut LIVE — une ligne par
    fenêtre Facile encore OUVERTE (``traquenard_uses``), délai « 2h05 »."""
    import time as _time

    uses = dict(getattr(kingdom, "traquenard_uses", None) or {})
    now_ts = int(_time.time())
    live = {str(t): int(u or 0) for t, u in uses.items() if int(u or 0) > now_ts}
    if not live:
        return []
    names: dict[str, str] = {}
    try:
        for item in await stack.kingdoms.kingdoms():
            kid = str(getattr(item, "id", "") or "")
            if kid in live:
                names[kid] = str(getattr(item, "name", "") or kid)
    except Exception:  # noqa: BLE001
        names = {}
    lines = ["", str(strings["conseil_traquenard_title"])]
    for target_id, until in sorted(live.items()):
        remaining = max(0, until - now_ts)
        lines.append(
            str(strings["conseil_traquenard_line"]).format(
                names.get(str(target_id), str(target_id)),
                f"{remaining // 3600}h{(remaining % 3600) // 60:02d}",
            )
        )
    return lines


async def _objectifs_lines(strings: dict[str, str], stack: Any, kingdom: Any) -> str:
    """The 🎯 block, ENRICHED with live data (objectif-possede-v1, T-D).

    Un objectif DÉJÀ POSSÉDÉ ne se lit JAMAIS « recherché » : une map de
    son royaume devient une priorité DÉFENSE, une civilisation déjà en
    main un souhait de MARIAGE. Sinon la ligne vit : la map porte son
    propriétaire (ou « destination inconnue »), l'alliance mariée porte
    son seigneur. Wiring défaillant = lignes brutes, jamais de crash.
    """
    goals = dict(getattr(kingdom, "council_objectives", None) or {})
    rows = {
        "target_kingdom": strings["conseil_objectif_kingdom"],
        "target_territory": strings["conseil_objectif_map"],
        "target_alliance": strings["conseil_objectif_alliance"],
    }
    parts: list[str] = []
    for kind, line in rows.items():
        label = str(goals.get(f"{kind}_label", "") or "").strip()
        if not label:
            continue
        key = str(goals.get(kind, "") or "")
        if kind == "target_territory" and await _territory_owned_by_kingdom(stack, kingdom, key):
            parts.append(strings["conseil_objectif_map_defend"].format(label))
            continue
        if kind == "target_alliance" and key in [
            str(civ) for civ in (getattr(kingdom, "civilizations", None) or [])
        ]:
            parts.append(strings["conseil_objectif_alliance_marry"].format(label))
            continue
        text = line.format(label)
        if kind == "target_territory":
            text += await _territory_owner_suffix(strings, stack, key)
        elif kind == "target_alliance":
            text += await _alliance_wed_suffix(strings, stack, key)
        parts.append(text)
    return "\n".join(parts) if parts else str(strings["conseil_objectifs_none"])


async def _territory_owned_by_kingdom(stack: Any, kingdom: Any, map_key: str) -> bool:
    """True when the map behind the goal already belongs to the kingdom."""
    if not map_key:
        return False
    try:
        territories = getattr(stack, "territories", None)
        if territories is None:
            return False
        for territory in await territories.territories():
            if str(getattr(territory, "map_key", "")) == map_key:
                return (
                    str(getattr(territory, "owner_kingdom_id", "") or "")
                    == str(getattr(kingdom, "id", ""))
                )
    except Exception:  # noqa: BLE001 — a failing read keeps the plain line
        logger.warning("kingdom lieux: territory ownership check failed", exc_info=True)
    return False


async def _territory_owner_suffix(strings: dict[str, str], stack: Any, map_key: str) -> str:
    """The sought map's live owner (or « destination inconnue »)."""
    if not map_key:
        return ""
    try:
        owner = ""
        for territory in await stack.territories.territories():
            if str(getattr(territory, "map_key", "")) == map_key:
                owner = str(getattr(territory, "owner_kingdom_id", "") or "")
                break
        if not owner:
            return strings["conseil_objectif_map_owner_suffix"].format(
                strings["conseil_objectif_map_unknown"]
            )
        for kingdom in await stack.kingdoms.kingdoms():
            if str(getattr(kingdom, "id", "")) == owner:
                return strings["conseil_objectif_map_owner_suffix"].format(
                    str(getattr(kingdom, "name", owner))
                )
        return strings["conseil_objectif_map_owner_suffix"].format(
            strings["conseil_objectif_map_unknown"]
        )
    except Exception:  # noqa: BLE001
        logger.warning("kingdom lieux: territory owner suffix failed", exc_info=True)
        return ""


async def _alliance_wed_suffix(strings: dict[str, str], stack: Any, civ_key: str) -> str:
    """The civ's wedded lord name, when an active marriage claims it."""
    if not civ_key:
        return ""
    try:
        for lord in await stack.kingdoms.lords():
            if not getattr(lord, "left", False) and str(
                getattr(lord, "married_civilization", "") or ""
            ) == civ_key:
                return strings["conseil_objectif_alliance_wed_suffix"].format(
                    str(getattr(lord, "display_name", "?"))
                )
    except Exception:  # noqa: BLE001
        logger.warning("kingdom lieux: alliance wed suffix failed", exc_info=True)
    return ""


async def _conseil_window(
    interaction: discord.Interaction,
    strings: dict[str, str],
    lord: Any,
    kingdom: Any,
    state: dict[str, Any],
) -> tuple[discord.ui.LayoutView, list[discord.File]]:
    stack = wiring()
    rank = await _conseil_rank(stack, kingdom)
    rank_display = (
        f"{_rank_medal(int(rank[0]))} {int(rank[0])}/{int(rank[1])}".strip()
        if int(rank[0] or 0) > 0 and int(rank[1] or 0) > 0
        else "—"
    )
    body = "\n".join(
        [
            strings["conseil_intro_l1"],
            strings["conseil_intro_l2"],
            strings["conseil_intro_l3"],
            "",
            strings["conseil_classement"].format(rank_display),
            strings["conseil_stats"].format(
                int(state.get("wallet", 0) or 0),
                len(state.get("territories") or []),
                len(getattr(kingdom, "civilizations", []) or []),
            ),
            strings["conseil_classement_hint"],
            "",
            f"## {strings['conseil_objectifs_title']}",
            await _objectifs_lines(strings, stack, kingdom),
            *await _traquenard_status_lines(strings, stack, kingdom),
        ]
    )
    viewer_is_king = str(getattr(lord, "role", "")) == "king"
    objectif = LieuxObjectifButton(strings["objectif_button"], king=viewer_is_king)
    rows = [[
        LieuxSeigneurieButton(strings["conseil_seigneurie_button"]).item,
        objectif.item,
        # classement-vue-v1 (Drasah 26/11, T-C) : entre 🎯 et 🚪 (la référence)
        _lieu_item(strings, "classement", discord.ButtonStyle.primary),
        _sortir_item(strings),
    ]]
    # vague2-actions-v1 (Drasah 21/11) : rangée 2 — les cartes d'action
    # 🧭 Exploration / 🪤 Traquenard (vertes si en réserve, grisées sinon,
    # jamais cachées — pattern _remparts_rows de la référence)
    rows.append(_conseil_cards_row(strings, state, kingdom))
    view = _lieu_window(
        strings,
        CONSEIL_SURFACE,
        discord.Colour.gold(),
        strings["conseil_title"].format(str(getattr(kingdom, "name", ""))),
        body,
        "attachment://salle_du_conseil.png",
        rows,
    )
    return view, _lieu_files("salle du conseil.png", "salle_du_conseil.png")


class LieuxSeigneurieButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]], template=rf"{_NS}:seigneurie"
):
    """🛡️ Seigneurie — the lords' roster (the real window is the realm's)."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80], custom_id=f"{_NS}:seigneurie", style=discord.ButtonStyle.success
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
        return cls(lieux_strings(_locale_of(interaction))["conseil_seigneurie_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from .realms import realm_strings, seigneurie_window

        await interaction.response.defer(ephemeral=True)
        stack = wiring()
        realm = await _shell_of(stack, str(getattr(interaction.user, "id", "")))
        # retour-testeurs-v1: realm_strings reads the INTERACTION (it
        # re-derives the locale itself) — a bare locale string crashed
        # every Seigneurie click after the defer.
        strings = realm_strings(interaction)
        if realm is None:
            await open_unique_ephemeral(interaction, content=strings["realm_gone_note"])
            return
        await open_unique_ephemeral(
            interaction,
            view=await seigneurie_window(interaction, realm, strings),
            back_target="conseil",
            back_slug=str(getattr(realm, "slug", "")),
            back_label=str(strings["realm_back_button"]),
        )


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 🎯 Objectif — the King's goal picker (realm-content-v1, porté synfoni-v1)
#
# Trois objectifs INDÉPENDANTS : ⚔️ royaume à focus, 🗺️ territoire
# recherché, 🤝 alliance souhaitée. Les pages (maps/civs > 25) se
# feuillettent ◀️ ▶️, chaque menu devient un objectif stagé, ✅ Valider
# sauvegarde (moteur) et rafraîchit l'épinglé 🎯 de Discussions.
# Le staging vit en mémoire (user id → choix) — éphémère par nature.
# ---------------------------------------------------------------------------

_OBJECTIF_KINDS = ("target_kingdom", "target_territory", "target_alliance")
_OBJECTIF_SELECT_KEYS = {
    "target_kingdom": "objectif_select_kingdom",
    "target_territory": "objectif_select_map",
    "target_alliance": "objectif_select_alliance",
}
_OBJECTIF_BOARD_KEYS = {
    "target_kingdom": "objectif_board_kingdom",
    "target_territory": "objectif_board_map",
    "target_alliance": "objectif_board_alliance",
}
_OBJECTIF_STAGING: dict[str, dict[str, str]] = {}
_OBJECTIF_REVEAL: dict[str, set[str]] = {}
