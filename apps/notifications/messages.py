from .models import Notification

Kind = Notification.Kind

MESSAGES = {
    Kind.REPORT_VERIFIED: {
        "fr": "Votre signalement {reference} a été vérifié.",
        "ar": "تم التحقق من بلاغك {reference}.",
        "en": "Your report {reference} has been verified.",
    },
    Kind.REPORT_REJECTED: {
        "fr": "Votre signalement {reference} n'a pas été retenu.",
        "ar": "لم يتم قبول بلاغك {reference}.",
        "en": "Your report {reference} was not accepted.",
    },
    Kind.REPORT_ASSIGNED: {
        "fr": "Une équipe a été désignée pour votre signalement {reference}.",
        "ar": "تم تكليف فريق بمعالجة بلاغك {reference}.",
        "en": "A team has been assigned to your report {reference}.",
    },
    Kind.REPORT_STARTED: {
        "fr": "L'intervention pour votre signalement {reference} a commencé.",
        "ar": "بدأ العمل على بلاغك {reference}.",
        "en": "Work has started on your report {reference}.",
    },
    Kind.REPORT_RESOLVED: {
        "fr": "Votre signalement {reference} a été résolu. Merci !",
        "ar": "تمت معالجة بلاغك {reference}. شكراً لك!",
        "en": "Your report {reference} has been resolved. Thank you!",
    },
    Kind.TEAM_ASSIGNMENT: {
        "fr": "Nouvelle intervention pour votre équipe : {reference}.",
        "ar": "مهمة جديدة لفريقك: {reference}.",
        "en": "New assignment for your team: {reference}.",
    },
    Kind.WORK_RETURNED: {
        "fr": "L'intervention {reference} doit être reprise.",
        "ar": "يجب استكمال العمل على البلاغ {reference}.",
        "en": "More work is needed on {reference}.",
    },
    Kind.PROOF_SUBMITTED: {
        "fr": "L'équipe a envoyé la preuve de résolution pour {reference}.",
        "ar": "أرسل الفريق إثبات معالجة البلاغ {reference}.",
        "en": "The team submitted proof of resolution for {reference}.",
    },
    Kind.CRITICAL_REPORT: {
        "fr": "Signalement critique : {reference}.",
        "ar": "بلاغ حرج: {reference}.",
        "en": "Critical report: {reference}.",
    },
    Kind.OVERDUE_REPORT: {
        "fr": "Le délai du signalement {reference} est dépassé.",
        "ar": "انقضت مهلة معالجة البلاغ {reference}.",
        "en": "Report {reference} has passed its deadline.",
    },
}


def render(kind, language, reference):
    return MESSAGES[kind][language].format(reference=reference)
