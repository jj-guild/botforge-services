"""The persistent realm's strings (royaume-persistant-v1) — fr/en parity.

Data rules: the artwork URL and every player-facing line are DATA
(#369 — season 2 tunes them without touching code). The hub flavor is
the designer's 20/11 capture, verbatim for fr.
"""

from __future__ import annotations

_Strings = dict[str, str]

_REALM_STRINGS: dict[str, _Strings] = {
    "fr": {
        # the hub's illustration (the mod's Lieux artwork, data — the
        # designer's 21/11 ask; swap the URL, never the code)
        "realm_artwork": (
            "https://raw.githubusercontent.com/jj-guild/botforge-services/"
            "c76f4aa07a82c8d75292a628315fb60d21fa9265/modules/mods/kingdom/"
            "assets/lieux/Royaume.png"
        ),
        "realm_hub_title": "🏰 {0}",
        "realm_hub_flavor": (
            "Les portes du château s'ouvrent — chaque lieu du royaume vit "
            "derrière sa porte. L'état du royaume siège en Salle du conseil."
        ),
        "realm_hub_dormant_note": (
            "-# Le royaume est hors saison — ses salles se rouvriront à "
            "l'entrée en saison."
        ),
        "realm_hub_awaiting_draft": (
            "-# Le royaume est accepté pour la saison — la draft starter "
            "partira au lancement de la saison par l'admin."
        ),
        # affaire 48 : le verdict est tombé, la clôture attend — le
        # monde se fige, la note l'explique sur le hub vivant.
        "realm_hub_frozen_note": (
            "-# La saison est terminée — les royaumes dorment en "
            "attendant la clôture."
        ),
        "realm_enter_button": "🏰 Entrée",
        "realm_back_button": "← Retour",
        # kingdom-report-v1 (Drasah 26/11, acté) : le signalement vit à
        # droite de l'Entrée, membres du royaume, Roi inclus — la ligne
        # part dans le journal admin (guichet fusionné, kind « report »).
        "report_button": "🚩 Signaler",
        "report_intro": (
            "Un souci en jeu ? Préviens le staff — ta ligne arrive dans le\n"
            "journal admin, un membre de l'équipe la traitera."
        ),
        "report_hint": "-# Choisis la nature du problème, puis décris-le clairement.",
        "report_cat_bug": "🐞 Bug de jeu",
        "report_cat_score": "⚔️ Litige de score",
        "report_cat_behavior": "👤 Comportement d'un joueur",
        "report_cat_other": "❓ Autre",
        "report_modal_title": "🚩 Signaler un problème",
        "report_text_label": "Que se passe-t-il ?",
        "report_text_placeholder": "Décris le problème en quelques phrases claires.",
        "report_empty_note": "⚠️ Un signalement a besoin d'une description — retente le bouton 🚩.",
        "report_done_note": (
            "✅ Signalement transmis au staff — il arrive dans le journal 📜 logs. Merci !"
        ),
        "report_cooldown_note": (
            "⏳ Tu viens déjà d'envoyer un signalement — retente dans {0} min."
        ),
        "report_log_line": "Signalement — {0} : {1}",
        # hub-dormant-actions (Drasah 21/11): à droite de l'Entrée, le
        # royaume endormi porte sa saison — la vue + l'acte du Roi
        "realm_hub_join_button": "⚔️ Inscrire son royaume",
        "realm_hors_jeu_zone": "⚙️ Réglages hors-jeu — ceci ne fait pas partie du jeu",
        "realm_user_settings_button": "⚙️ Paramètres utilisateur",
        "user_settings_title": "⚙️ Mes paramètres",
        "user_settings_hint": "Ta couronne et ton fief, lus en direct.",
        "user_settings_crown_line": "👑 Tu es le Roi fondateur de « {0} » — ta couronne est à vie, ta maison t'attend.",
        "user_settings_fief_line": "🛡️ Tu es seigneur de « {0} » — un fief actif à la fois.",
        "user_settings_free_line": "Tu ne portes ni couronne ni fief — « Choisir mon camp » t'ouvre les portes.",
        "realm_gone_note": "Ce royaume n'existe plus.",
        "realm_error_note": "Une panne passagère — la porte s'est refermée, retente dans un instant.",
        "home_title": "🏰 {0} — chez soi",
        "home_intro": "Royaume de **{king}** · {count}",
        "home_members_line": "{count} membre(s)",
        "home_presentation_excerpt": "📝 {0}",
        "home_join_pending": "📬 Une demande d'entrée en saison est en attente de validation.",
        "home_not_member": "Seuls les membres du royaume peuvent entrer chez eux.",
        "seigneurie_button": "🛡️ Ma seigneurie",
        "seigneurie_title": "Ma seigneurie — {0}",
        "seigneurie_foundation": "📜 Fondé le {when} par **{king}**",
        "seigneurie_crown_hint": "Transfert de couronne — choisis le nouveau Roi :",
        "seigneurie_crown_placeholder": "👑 Le nouveau Roi",
        "crown_done": "👑 La couronne est transmise — le royaume change de Roi.",
        "crown_error": "❌ Transfert refusé : seul le Roi tranche, vers un membre.",
        "presentation_button": "📝 Présentation",
        "presentation_title": "📝 Présentation — {0}",
        "presentation_empty": "_Aucune présentation pour l'instant — le Roi peut écrire ici._",
        "presentation_king_hint": "-# Réservée au Roi : la vitrine du royaume pour « Joindre un Royaume ».",
        "presentation_edit_button": "✏️ Modifier",
        "presentation_modal_title": "📝 La présentation du royaume",
        "presentation_saved": "✅ Présentation enregistrée.",
        "presentation_error": "❌ Seul le Roi peut écrire la présentation.",
        "season_button": "📺 Voir la saison",
        "season_title": "📺 Voir la saison",
        "season_none": (
            "Pas de saison en cours — un admin doit lancer la saison depuis le cockpit ⚙️. "
            "Dès qu'elle existe (et si le sas est ouvert), le bouton « S'inscrire à la saison » apparaîtra ici."
        ),
        "season_running": "Une saison est en cours (démarrée le {when}).",
        "season_join_hint": (
            "Le royaume peut demander son entrée dans la saison — un admin "
            "acceptera ou refusera (la draft starter est l'acte d'entrée)."
        ),
        "season_join_button": "S'inscrire à la saison",
        "season_join_closed": (
            "⛔ Le sas des inscriptions à la saison est fermé pour le "
            "moment (la régie du serveur décide)."
        ),
        "season_join_requested": "📬 Demande d'entrée en saison envoyée — un admin la validera.",
        # sas-v2 (Drasah 5/12) : la salle d'attente vit SANS saison
        "season_join_waitlist": (
            "📬 Demande déposée dans le sas — aucune saison n'est lancée : "
            "ton royaume attend dans la salle, il partira avec le lancement."
        ),
        "season_join_withdraw_button": "↩️ Retirer ma demande",
        "season_join_withdrawn": "↩️ Demande retirée — ton royaume a quitté le sas.",
        "season_join_withdraw_denied": "👑 Seul le Roi du royaume peut retirer la demande.",
        "season_join_pending": "📬 Une demande d'entrée en saison est déjà en attente.",
        "season_join_error": "❌ La demande a échoué : seul le Roi peut l'envoyer.",
        # inscription-receipt-v1 (Drasah 03/12) : le reçu d'inscription
        # et son bouton rouge — les règles d'état vivent dans le code,
        # les mots sont des DONNÉES (fr/en parité).
        "season_join_cancel_button": "🗑️ Annuler la demande d'inscription",
        "season_join_already_validated": (
            "✅ Ta demande a déjà été validée — l'annulation n'est plus possible."
        ),
        "season_join_cancel_closed": (
            "⛔ L'annulation n'est plus possible ici — la demande est déjà partie."
        ),
        "season_engaged_line": "🏆 Le royaume joue la saison **{season}** — royaume moteur : **{kingdom}**. Les salons sont ouverts.",
        "palmares_button": "🏆 Palmarès",
        "palmares_title": "🏆 Palmarès — {0}",
        "palmares_empty": "Le royaume n'a pas encore joué de saison.",
        "palmares_line": "• **{season}** {note}",
        "quit_button": "🚪 Quitter le royaume",
        "quit_done": "🚪 Tu as quitté le royaume — à bientôt.",
        "quit_error": "❌ Le Roi ne peut pas quitter son royaume (transfert ou dissolution).",
    },
    "en": {
        "realm_artwork": (
            "https://raw.githubusercontent.com/jj-guild/botforge-services/"
            "c76f4aa07a82c8d75292a628315fb60d21fa9265/modules/mods/kingdom/"
            "assets/lieux/Royaume.png"
        ),
        "realm_hub_title": "🏰 {0}",
        "realm_hub_flavor": (
            "The castle gates open — every place of the realm lives behind "
            "its door. The realm's state sits in the Council chamber."
        ),
        "realm_hub_dormant_note": (
            "-# The realm is off-season — its halls reopen on season entry."
        ),
        "realm_hub_awaiting_draft": (
            "-# The realm is accepted for the season — the starter draft "
            "will fire when the admin launches the season."
        ),
        # affaire 48 — the frozen note (the world awaits the close).
        "realm_hub_frozen_note": (
            "-# The season is over — the realms sleep until the close."
        ),
        "realm_enter_button": "🏰 Enter",
        "realm_back_button": "← Back",
        # kingdom-report-v1 (Drasah 26/11) — the report door, right of Enter.
        "report_button": "🚩 Report",
        "report_intro": (
            "An in-game issue? Warn the staff — your line lands in the\n"
            "admin journal, a staff member will handle it."
        ),
        "report_hint": "-# Pick the nature of the problem, then describe it clearly.",
        "report_cat_bug": "🐞 Game bug",
        "report_cat_score": "⚔️ Score dispute",
        "report_cat_behavior": "👤 A player's behavior",
        "report_cat_other": "❓ Other",
        "report_modal_title": "🚩 Report a problem",
        "report_text_label": "What is going on?",
        "report_text_placeholder": "Describe the problem in a few clear sentences.",
        "report_empty_note": "⚠️ A report needs a description — try the 🚩 button again.",
        "report_done_note": "✅ Report sent to the staff — it lands in the 📜 logs journal. Thanks!",
        "report_cooldown_note": "⏳ You just sent a report — try again in {0} min.",
        "report_log_line": "Report — {0}: {1}",
        # hub-dormant-actions (Drasah 21/11): beside the door, the
        # dormant realm carries its season — the view + the King's act
        "realm_hub_join_button": "⚔️ Enroll the realm",
        "realm_hors_jeu_zone": "⚙️ Out-of-game settings — this is not part of the game",
        "realm_user_settings_button": "⚙️ User settings",
        "user_settings_title": "⚙️ My settings",
        "user_settings_hint": "Your crown and your fief, read live.",
        "user_settings_crown_line": "👑 You are the founding King of {0} — your crown is for life, your home awaits.",
        "user_settings_fief_line": "🛡️ You serve {0} — one active fief at a time.",
        "user_settings_free_line": "You carry neither crown nor fief — the camp door is open to you.",
        "realm_gone_note": "This realm no longer exists.",
        "realm_error_note": "A passing glitch — the door closed on its own, try again in a moment.",
        "home_title": "🏰 {0} — home",
        "home_intro": "Realm of **{king}** · {count}",
        "home_members_line": "{count} member(s)",
        "home_presentation_excerpt": "📝 {0}",
        "home_join_pending": "📬 A season entry request is awaiting validation.",
        "home_not_member": "Only the realm's members may enter their home.",
        "seigneurie_button": "🛡️ My lordship",
        "seigneurie_title": "My lordship — {0}",
        "seigneurie_foundation": "📜 Founded on {when} by **{king}**",
        "seigneurie_crown_hint": "Crown transfer — pick the next King:",
        "seigneurie_crown_placeholder": "👑 The next King",
        "crown_done": "👑 The crown is handed over — the realm has a new King.",
        "crown_error": "❌ Transfer refused: only the King may hand the crown to a member.",
        "presentation_button": "📝 Presentation",
        "presentation_title": "📝 Presentation — {0}",
        "presentation_empty": "_No presentation yet — the King may write here._",
        "presentation_king_hint": "-# King only: the realm's showcase for « Join a Realm ».",
        "presentation_edit_button": "✏️ Edit",
        "presentation_modal_title": "📝 The realm's presentation",
        "presentation_saved": "✅ Presentation saved.",
        "presentation_error": "❌ Only the King may write the presentation.",
        "season_button": "📺 Watch the season",
        "season_title": "📺 Watch the season",
        "season_none": (
            "No season running — an admin must launch the season from the cockpit ⚙️. "
            "As soon as it exists (and the sas is open), the « Join the season » button appears here."
        ),
        "season_running": "A season is running (started {when}).",
        "season_join_hint": (
            "The realm may request its season entry — an admin will "
            "accept or refuse (the starter draft IS the act of entry)."
        ),
        "season_join_button": "Sign up for the season",
        "season_join_closed": (
            "⛔ The season-entry sas is closed right now (the server's "
            "régie decides)."
        ),
        "season_join_requested": "📬 Season entry request sent — an admin will validate it.",
        # sas-v2 (Drasah 5/12) : the waiting room lives WITHOUT a season
        "season_join_waitlist": (
            "📬 Request dropped in the sas — no season launched yet: your "
            "realm waits in the room, it departs with the launch."
        ),
        "season_join_withdraw_button": "↩️ Withdraw my request",
        "season_join_withdrawn": "↩️ Request withdrawn — your realm left the sas.",
        "season_join_withdraw_denied": "👑 Only the realm's King can withdraw the request.",
        "season_join_pending": "📬 A season entry request is already pending.",
        "season_join_error": "❌ The request failed: only the King may send it.",
        # inscription-receipt-v1 (Drasah 03/12) — fr/en parity.
        "season_join_cancel_button": "🗑️ Cancel the sign-up request",
        "season_join_already_validated": (
            "✅ Your request has already been validated — cancellation is no longer possible."
        ),
        "season_join_cancel_closed": (
            "⛔ Cancellation is no longer possible here — the request has already flown."
        ),
        "season_engaged_line": "🏆 The realm plays season **{season}** — engine kingdom: **{kingdom}**. The halls are open.",
        "palmares_button": "🏆 Records",
        "palmares_title": "🏆 Records — {0}",
        "palmares_empty": "The realm has not played a season yet.",
        "palmares_line": "• **{season}** {note}",
        "quit_button": "🚪 Leave the realm",
        "quit_done": "🚪 You left the realm — see you soon.",
        "quit_error": "❌ The King cannot leave his realm (transfer or dissolution).",
    },
}


def realm_strings(locale: str) -> _Strings:
    """The realm strings for one locale (fr default)."""
    base = _REALM_STRINGS["fr"] if str(locale).lower().startswith("fr") else _REALM_STRINGS["en"]
    return dict(base)


__all__ = ["realm_strings"]
