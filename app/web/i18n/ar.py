"""Arabic strings for the report document (2026-12-06).

The same keys as :mod:`app.web.i18n.en`, for the report only: the document, the
PDF and the sample page. The rest of the interface is still English, so the keys
this module does not carry fall back to English there; the report's own keys are
covered here in full and ``tests/test_report_surface.py`` fails if one is
missing, so the Arabic edition cannot quietly print English in the middle of an
Arabic page.

Written as Arabic, not as a word-for-word rendering of the English. Three rules
carried over from the English catalogue and held here:
- the three outcomes are وُجد / لم يُوجد / لم يُمكن الفحص, and they are never
  softened: «لم يُمكن الفحص» is neither a yes nor a no;
- no claim the product cannot support. The limits section is as strong in Arabic
  as in English, sentence for sentence;
- technical identifiers, platform names, URLs and the hash stay in Latin script
  and are laid out left to right inside the Arabic line.

Digits are Western (0-9) everywhere in this edition, including the counts, the
confidence scores and the timestamps, so one report never mixes two numeral
systems. Placeholders use str.format names, e.g. {n}; values passed in are
numbers or data, never markup.
"""

LANG = "ar"

#: Counted nouns in Arabic, in the four bands the language agrees on:
#: one, two, three to ten (broken plural, genitive), eleven and above (singular accusative).
PLURALS = {
    "check": ("فحص واحد", "فحصان", "فحوص", "فحصًا"),
    "platform": ("منصّة واحدة", "منصّتان", "منصّات", "منصّة"),
    "run": ("تشغيل واحد", "تشغيلان", "تشغيلات", "تشغيلًا"),
    "result": ("نتيجة واحدة", "نتيجتان", "نتائج", "نتيجة"),
    "pair": ("زوج واحد", "زوجان", "أزواج", "زوجًا"),
    "identifier": ("معرّف واحد", "معرّفان", "معرّفات", "معرّفًا"),
}
DIR = "rtl"

STRINGS = {
    # ---- shared words
    "app_name": "TRACE",
    "doc_title": "تقرير",
    "rep_for": "تقرير عن",
    "report_for": "تقرير عن",
    "operator_note": "اسم مُعرَّف ذاتيًا، غير موثَّق",
    "utc": "UTC",
    "not_recorded": "غير مسجّل",
    "none_recorded": "غير مسجّل",
    "none": "لا شيء.",
    "none_inline": "لا شيء",
    "theme_toggle": "تبديل السمة اللونية",
    "schema_word": "المخطط",
    "confidence_word": "درجة الثقة",
    "found": "وُجد",
    "not_found": "لم يُوجد",
    "cnc": "لم يُمكن الفحص",
    "kind_username": "اسم مستخدم",
    "kind_email": "بريد إلكتروني",
    "kind_phone": "هاتف",
    "status_completed": "مكتمل",
    "status_pending": "لم يبدأ",
    "status_running": "جارٍ",
    "status_cancelled": "ملغى",
    "status_failed": "فشل",

    # ---- heading and meta
    "doc_meta_line": "{status} - {operator} ({operator_note}) - أُنشئ في {created} - صُدِّر في {exported} بواسطة {exported_by}",
    "proves_username": "ما يثبته هذا التقرير: حسابات مؤكَّدة على المنصّات التي فُحصت. وهو لا يقول شيئًا عن منصّات لم تُسأل.",
    "proves_phone": "ما يثبته هذا التقرير: الرقم نفسه (الدولة، والمنطقة، ونوع الخط). وهو لا يبحث عن حسابات.",

    # ---- the incompleteness band
    "banner_pending": "لم يُشغَّل الفحص. لم يُتواصل مع أي منصّة. القائمة الفارغة ليست نتيجة سلبية.",
    "banner_running": "الفحص ما زال جاريًا. ما يظهر هنا هو ما انتهى حتى الآن.",
    "banner_cancelled": "أُلغي الفحص قبل أن يكتمل. الفحوص التي لم تُجرَ غائبة وليست سلبية.",
    "banner_failed": "فشل الفحص. النتائج جزئية. الفراغ هنا ليس «لم يُوجد».",
    "banner_noanswer": "اكتمل الفحص، لكن {n} من الفحوص لم تُجب.",
    "banner_noanswer_body": "{failed} فشل، و{interrupted} انقطع، و{cancelled} أُلغي. وهذه ليست نتائج سلبية.",
    "nothing_head": "لم يُفحص شيء.",
    "nothing_body": "لا توجد منصّة مقبولة تستطيع الإجابة عن هذا النوع من المعرّفات، فلم يسأل الفحص أحدًا. والتقرير الفارغ هنا ليس نتيجة سلبية.",

    # ---- the counts
    "doc_complete_line": "اكتمل الفحص: وُجد {found}، وتعذّر فحص {cnc}، من أصل {total_phrase}.",
    "doc_partial_line": "يغطّي هذا التقرير {n} نتيجة مسجّلة حتى الآن. لم ينتهِ الفحص نهاية سليمة، فالأرقام حدّ أدنى.",
    "sec_found": "حسابات وُجدت",
    "sec_not_found": "حسابات لم تُوجد",
    "sec_could_not_check": "فحوص لم يُمكن إتمامها",
    "doc_recorded_evidence": "الدليل المسجّل:",
    "doc_does_not_cover": "ما لا يغطّيه هذا الدليل:",

    # ---- table headings
    "col_platform": "المنصّة",
    "col_identifier": "المعرّف",
    "col_link": "الرابط",
    "col_reason": "السبب",
    "col_category": "التصنيف",
    "col_confidence": "الثقة",
    "col_when": "الوقت",
    "col_actor": "المُنفِّذ",
    "col_action": "الإجراء",
    "col_summary": "الخلاصة",
    "doc_cnc_rate_limited": "المنصّة رفضت الطلب لأن فيه طلبات كثيرة. مردّتش أصلًا، فمفيش أي استنتاج عن الحساب ده.",
    "doc_cnc_error": "الطلب فشل قبل ما المنصّة ترد. مفيش أي استنتاج عن الحساب ده.",
    "doc_cnc_unknown": "المنصّة ردت، بس الرد مش بيفرّق بين حساب موجود وحساب مش موجود. مفيش استنتاج في أي اتجاه.",

    # ---- what was not checked
    "nc_title": "ما لم يُفحص",
    "nc_intro": "ما لم يسأله الفحص أو لم يُكمله. وهو جزء من النتيجة لا هامش عليها.",
    "doc_nc_not_asked": "معرّفات لا تستطيع أي منصّة مقبولة فحصها",
    "doc_nc_skipped": "أزواج استُبعدت من الخطة",
    "doc_nc_skipped_note": "لم تُرسل قطّ، لأن المنصّة لا تستطيع الإجابة عن هذا النوع من المعرّفات. ولا صفّ لها هنا، وغياب الصفّ يعني أن السؤال لم يُرسل، لا «لم يُوجد».",
    "doc_nc_skipped_after": "، وهي لا تستطيع الإجابة عن {kind}",
    "doc_nc_skipped_join": "؛ ",
    "doc_nc_skipped_names_intro": "استُبعدت للسبب نفسه:",
    "doc_nc_plan_missing": "سجلّ الخطة غير متاح، فلا يمكن سرد هذه البنود.",
    "doc_nc_unselected": "المنصّات التي طلبها هذا الفحص",
    "doc_nc_selection_missing": "لم يسجّل هذا الفحص المنصّات التي طلبها.",

    # ---- the action log
    "action_log": "سجلّ الإجراءات",
    "action_log_empty": "لم يُسجَّل أي إجراء لهذا الفحص.",
    "action_log_probes": "سُجّلت {n} فحوصًا للمنصّات، واحد لكل منصّة. دليل كل فحص في صفحة هذا التشغيل وفي التصدير؛ وتبقى المدخلات المفردة في سجل هذا الفحص وفي ملف JSON الخاص به.",
    "action_log_note": "كل إجراء مسجّل لهذا الفحص، من الأقدم إلى الأحدث. الأسماء مُعرَّفة ذاتيًا وغير موثَّقة. وتبقى قيود الفحص المحذوف أثرًا على أنه حُذف.",
    "redacted": "حُذف المحتوى مع الفحص المحذوف",

    # ---- method and limits
    "method_h": "الطريقة",
    "method_p": "تُسأل كل منصّة مباشرة، مرّة واحدة لكل معرّف. وتُقرأ الأجوبة على أنها «وُجد» أو «لم يُوجد» أو «لم يُمكن الفحص». و«لم يُمكن الفحص» ليس نعمًا ولا لا: هو سؤال طُرح ولم يُجَب، أو لم يُطرح. النتائج مؤشّرات، وليست إثباتًا للهوية. ودرجة الثقة تصف قوّة الدليل خلف نتيجة واحدة، وليست احتمال أن يعود حسابان إلى شخص واحد. ولا يُستخدم هذا الفحص إلا على حساباتك، أو على حسابات وافق أصحابها.",
    "limits_h": "حدود هذا التقرير",
    "limits_p": "لم تُسأل كل المنصّات، ولم تُسأل أي منصّة أكثر من مرّة في هذا الفحص. والفحص الذي لم يُجب ليس نتيجة سلبية، والفحص الملغى أو الفاشل حدّ أدنى لا حصر. وقد تغيّر منصّة حسابًا أو تحذفه بعد الفحص، فقد يكون الحساب موجودًا الآن ولم يكن موجودًا وقتها، أو العكس. ولا شيء في هذا التقرير يُثبت مَن يتحكّم بالحساب، ولا درجة ثقة احتمالًا. واسم المُنفِّذ هو ما كتبه الطالب، لا ما تحقّقت منه المنصّة.",
    "disclaimer": "هذا التقرير سجلّ لفحوص أُجريت على منصّات عامة. «وُجد» يعني أن المنصّة أجابت عن هذا المعرّف. و«لم يُوجد» يعني أن المنصّة أجابت ولم تعرفه. و«لم يُمكن الفحص» ليس هذا ولا ذاك: سؤال طُرح ولم يُجَب، أو لم يُطرح أصلًا. النتائج مؤشّرات، وليست إثباتًا لهوية.",

    # ---- footer
    "footer_hash": "بصمة SHA-256 لجسم JSON",
    "footer_limits": "اسم المُنفِّذ هو ما كتبه الطالب. والبصمة تُظهر أن هذا الملف يطابق تصدير JSON الخاص به، ولا تُظهر أن قاعدة البيانات لم تُعدَّل. وهذا الملف لا يحتوي قيد تصديره.",
    "footer_meta": "المخطط {schema} - الإصدار {app} - {id}",
    "page_footer": "صفحة {n}",

    # ---- the sample page
    "sample_title": "تقرير نموذجي",
    "sample_band_head": "تقرير نموذجي - المعرّف «{handle}»",
    "sample_band_body": "هذه صفحة عرض، وليست نتيجة فحص حقيقي. المعرّف مستعار من نطاق محفوظ للتوثيق ولا يخصّ شخصًا، والنتائج أدناه بيانات نموذجية أُعدّت لعرض شكل التقرير. ولا يُرسل شيء إلى أي منصّة عند فتح هذه الصفحة.",
    "sample_link": "تقرير نموذجي",
    # ---- the site's own chrome, for the pages that exist in Arabic
    "nav_main": "الرئيسية",
    "nav_home_label": "الصفحة الرئيسية لـ TRACE",
    "home_census_note": "هذه الأعداد إحصاء مكتوب في جدول الاستبعاد، لا نتيجة فحص حي: الجدول يسجّل ما فُحص يدويًا. فحص اليوزرنيم بيسأل {queried} من {catalog} منصّة في الكتالوج، منهم {verified} متحقق منهم، و{email_on} من {email_all} لفحص البريد الإلكتروني و{phone_on} من {phone_all} لفحص الهاتف.",
    "nav_how": "كيف يعمل",
    "nav_method": "الطريقة",
    "nav_ethics": "الأخلاقيات",
    "nav_history": "السجلّ",
    "nav_statistics": "الأرقام",
    "foot_line": "مشروع تخرّج - مؤشّرات، وليست إثبات هوية.",
    "foot_conf": "درجة الثقة تصف الدليل على نتيجة واحدة، وليست احتمال أن يعود حسابان إلى الشخص نفسه.",
    "stats_title": "الأرقام",
    "stats_h1": "ما تجمعه الصفوف المحفوظة",
    "stats_lead": "ثلاثة أعداد، كل واحد منها مقروء من صفوف حفظها هذا المشروع، ومعه العدد الكلّي الذي حُسب منه. لا شيء هنا مقدَّر، ولا شيء مستخرج من عيّنة.",
    "stats_coverage_h": "تغطية المنصّات",
    "stats_coverage_note": "كل منصّة يسجّلها جدول الاستبعاد، وكيف انتهت كل واحدة منها. هذا تدقيق ما فُحص ولماذا استُبعد أغلبه، وليس قائمة المنصّات التي يمكن تشغيلها عليها اليوم.",
    "stats_coverage_pop": "مقروء من phase3-evidence/exclusions.json، وهو مولَّد من docs/collectors/EXCLUSIONS.md: {platforms} في الجدول.",
    "stats_outcomes_h": "نتائج التشغيلات",
    "stats_outcomes_note": "كل فحص سجّلته التشغيلات المحفوظة، موزّعًا على الحالة التي انتهى إليها. الفحص الذي لم يعطِ جوابًا يُعدّ منفصلًا عن النتيجة السلبية، والزوج الذي تركته الخطة يُعدّ متروكًا لا غائبًا.",
    "stats_outcomes_pop": "{checks} في {runs}. المتروك يُعدّ من خطة كل تشغيل ومن صفوفه: أزواج تركتها الخطة وأزواج لم يُرسل منها شيء لأن التشغيل توقّف، ولم يُسأل عنها أي منصّة.",
    "stats_confidence_h": "درجة الثقة في النتائج الموجودة",
    "stats_confidence_note": "قيم الثقة المسجّلة فعلًا على النتائج الموجودة، وكم نتيجة تحمل كل قيمة. درجة الثقة تصف الدليل على نتيجة واحدة، وليست احتمال أن يعود حسابان إلى الشخص نفسه. وهذه هي القيم المسجّلة، لا شرائح اخترعت للرسم.",
    "stats_confidence_pop": "{results} تحمل قيمة ثقة.",
    "stats_skipped": "متروك",
    "stats_bucket_ADMITTED": "مقبولة",
    "stats_bucket_QUALIFIED": "مؤهَّلة",
    "stats_bucket_EXCLUDED": "مستبعَدة",
    "stats_bucket_PENDING": "بانتظار الالتقاط",
    "stats_empty": "لا صفوف بعد، فلا شيء يُرسم. يظهر العدد هنا بمجرّد حفظ تشغيل واحد.",
    "stats_table_label": "الأرقام نفسها",
    "stats_note_footer": "كل رقم في هذه الصفحة معدود من صفوف في هذه النسخة، أو من جدول الاستبعاد المودَع حيث تقول الفقرة ذلك. والرسوم مأخوذة من هذه الأعداد، لا من عيّنة منها.",
    "download_pdf": "نسخة PDF",
    "export_when_done": "نسخة HTML ونسخة PDF بتفتح لما التشغيل ده يخلص.",
    "download_html": "نسخة HTML",
    "other_language": "English",
    "report_language_switch": "لغة التقرير",
    # --- the identifier panels, and the words a count chooses between
    "phone_h": "بيانات الرقم",
    "phone_number": "الرقم",
    "phone_country": "الدولة (رمز التسجيل)",
    "phone_region": "المنطقة",
    "phone_line": "نوع الخط",
    "phone_carrier": "المشغّل",
    "phone_timezone": "المنطقة الزمنية للتخصيص",
    "phone_valid": "صالح وفق الترقيم الدولي",
    "phone_disclaimer": "ما يعنيه هذا",
    "email_breaches": "التسريبات",
    "email_breach_found": "اتلاقت تسريبات",
    "email_breach_not_found": "مفيش تسريبات معروفة",
    "email_breach_unknown": "ماقدرناش نفحص",
    "email_breach_src": "المصدر: XposedOrNot (مجاني وعام)",
    "email_breach_count": "عدد التسريبات",
    "email_breach_nodate": "التاريخ مش متاح",
    "email_breach_name": "الاسم",
    "email_breach_date": "التاريخ",
    "email_h": "بيانات العنوان ونطاقه",
    "email_warning": "Gravatar بيرد على بحث البروفايل وXposedOrNot بيرد على بحث التسريبات، الاتنين مجانيين ومن غير مفتاح. بحث السمعة (EmailRep وHunter) مش داخل في النسخة دي، وقايمة المواقع اللي الإيميل مسجل عليها مش متغطية.",
    "breach_scope_note": "التسريبات متغطية بمصدر مجاني اسمه XposedOrNot: قسم الإيميل بيعرض التسريبات المعروفة للعنوان مع تواريخها، أو بيقول صراحة إن مفيش تسريبات معروفة. اللي مش متغطي: قايمة المواقع اللي الإيميل مسجل عليها، لأن مفيش مصدر مجاني بيدّيها. نتيجة التسريبات اللي ماقدرناش نقراها بتظهر ماقدرناش نفحص، مش سليم.",
    "email_address": "العنوان",
    "email_domain": "النطاق",
    "email_role": "صندوق وظيفي",
    "email_mx": "سجلات MX",
    "email_spf": "سياسة SPF",
    "email_dmarc": "سياسة DMARC",
    "email_rdap": "بيانات تسجيل النطاق (RDAP)",
    "email_disposable": "نطاق بريد مؤقت",
    "email_mx_found": "موجود",
    "email_mx_not_found": "غير موجود",
    "email_mx_unknown": "تعذّر التحقق",
    "yes": "نعم",
    "no": "لا",
    "col_category": "الفئة",
    "extras_domain_h": "أمن بريد النطاق",
    "extras_reg_h": "مؤشرات التسجيل",
    "check_one": "فحص",
    "check_other": "فحوص",
    "pair_one": "زوج",
    "pair_other": "أزواج",
    "identifier_one": "معرّف",
    "identifier_other": "معرّفات",
    "doc_complete_line_one": "اكتمل الفحص: وُجد {found}، وتعذّر فحص {cnc}، من فحص منصّة واحد.",
    "banner_noanswer_head": "اكتمل الفحص، لكن {n} {noun} بلا جواب.",
    "nothing_body_phone": (
        "لم يُتواصل مع أي جهة. يُحلَّل رقم الهاتف من بيانات مرجعية عن نطاق التخصيص، "
        "فلهذا الفحص نتيجة تُعرض دون أن يُسأل أحد: اللوحة أدناه. لم يكن هناك ما يُسأل، "
        "ولم يفشل أي سؤال."
    ),
    "nothing_body_skipped": (
        "لا توجد منصّة مقبولة تستطيع الإجابة عن هذا النوع من المعرّفات، فلم يسأل الفحص أحدًا، "
        "واستبعدت الخطة {phrase} لم تُطرح على أي منصّة. والتقرير الفارغ هنا ليس نتيجة سلبية."
    ),
    "nothing_body_phone_skipped": (
        "لم يُتواصل مع أي جهة. يُحلَّل رقم الهاتف من بيانات مرجعية عن نطاق التخصيص، "
        "فلهذا الفحص نتيجة تُعرض دون أن يُسأل أحد. واستبعدت الخطة {phrase} لم تُطرح على أي "
        "منصّة، فهي ليست غيابات."
    ),
    "doc_nc_phone_note": "يُحلَّل الرقم دون اتصال من بيانات مرجعية: لم تُسأل أي منصّة عنه.",
    # --- the action log, composed in this edition from the entry's own numbers
    "audit_investigation.created": "أُنشئ الفحص لمعرّف واحد، مع إقرار أساس المعالجة.",
    "audit_investigation.run_started": (
        "بدأ التشغيل: {total_tasks_phrase} في الخطة، وتُرك {skipped_pairs_phrase} (هدف ومنصّة) "
        "خارجها لأن المنصّة لا تستطيع الإجابة عن هذا النوع من المعرّفات. لم يُرسل شيء إلى "
        "المنصّات: كل فحص هو قراءة عامة واحدة."
    ),
    "audit_investigation.completed": (
        "انتهى التشغيل: أُجيب عن {completed_tasks} من {total_tasks_phrase} في التشغيل، "
        "وفشل {failed_tasks}، وانقطع {interrupted_tasks}."
    ),
    "audit_investigation.failed": (
        "لم يكتمل التشغيل: أُجيب عن {completed_tasks} من {total_tasks}، وفشل {failed_tasks}، "
        "وانقطع {interrupted_tasks}."
    ),
    "audit_investigation.cancelled": "أُلغي التشغيل بعد {completed_tasks} من {total_tasks_phrase}.",
    "home_title": 'افحص معرّفًا',
    "home_count": '{admitted} منصّة مقبولة، من {examined} فُحصت',
    "home_count_live": "{enabled} منصّة مفعّلة، من {catalog} في الكتالوج",
    "home_h1": 'افحص معرّفًا على منصّات عامة، وشوف إيه اللي ماتفحصش.',
    "home_lead": 'كل منصّة بتتسأل مباشرة. الإجابة واحدة من تلاتة: موجود، مش موجود، أو مش قادر أتحقق. من {examined} منصّة اتفحصت، {admitted} مقبولة في الكتالوج، {qualified} منها مؤهّلة بقياس، {capture_pending} مستنية قياس، و{excluded} مستبعدة بسبب موثّق.',
    "home_catalog_health": 'آخر فحص ذاتي شغّلته الخدمة على المصادر المسجّلة عندها (مش إجمالي الكتالوج اللي فوق): {sentence}',
    "home_how": 'إزاي بيشتغل',
    "home_method": 'الطريقة',
    "home_ethics": 'استخدمه بمسؤولية',
    "home_ethics_p": 'افحص حساباتك، أو حسابات صاحبها وافق. النتيجة دليل يستحق المتابعة، مش إثبات هوية. التحقيقات بتتسجّل في سجل تدقيق لا يُعدّل.',
    "home_recent": 'آخر التحقيقات',
    "home_view_history": 'شوف السجل',
    "home_all_link": 'الكل ({n})',
    "home_all_n": 'الكل ({n})',
    "home_start": 'ابدأ الفحص',
    "home_after": 'اضغط Enter عشان تبدأ. مفيش أي حاجة بتتبعت قبل ما تبدأ.',
    "home_input_label": 'اسم مستخدم، بريد إلكتروني أو رقم هاتف',
    "home_placeholder": 'اسم مستخدم أو بريد إلكتروني أو رقم هاتف',
    "home_consent_html": 'ده <b>حسابي أنا</b>، أو صاحبه <b>وافق</b> على الفحص.',
    "home_operator_label": 'اسمك (اختياري، بتكتبه بنفسك، مش موثّق)',
    "home_kind_note_html": '<b>خد بالك:</b> مفيش منصّة مقبولة تقدر تفحص النوع ده من المعرّفات، فمش هينفع يتفحص.',
    "home_select_all": 'اختار الكل',
    "home_select_none": 'شيل الكل',
    "home_platforms_sel_html": 'المنصّات: <span id="plats-count">{count}</span> مصدر مختار، منها {asked} بيجاوبوا على يوزرنيم',
    "home_sample_link": 'شوف تقرير كامل',
    "home_sample_hint": '- تقرير جاهز على اسم مستخدم وهمي، فيه قسم "لم يُفحص" وسجل الإجراءات وملف PDF.',
    "home_step1_t": 'الخطة',
    "home_step1_p": 'كل معرّف بيتقابل مع المنصّات اللي تقدر ترد على نوعه. الأزواج اللي مش هتقدر بتتسجّل على إنها لم تُفحص.',
    "home_step2_t": 'السؤال',
    "home_step2_p": 'كل منصّة بتتسأل مباشرة، مرة واحدة لكل معرّف. التقدّم بيتحسب من إجابات حقيقية.',
    "home_step3_t": 'الحكم',
    "home_step3_p": 'كل إجابة بتتصنّف موجود أو مش موجود أو مش قادر أتحقق، ومعاها جملة الدليل وإيه اللي مش مغطّى.',
    "home_step4_t": 'التسجيل',
    "home_step4_p": 'كل إجراء بيتكتب في سجل تدقيق append-only باسم المشغّل اللي كتبه.',
    "who_label": 'التسمية (اختياري)',
    "js": {
        'copied': 'اتنسخ', 'copy_failed': 'النسخ فشل', 'delete_confirm': 'تحذف التحقيق ده وكل نتايجه؟',
        # The live screen, in this language. The script used to read the English table on
        # every page, so an Arabic run reported its own result in English; these are the
        # words that screen needs, and any key still missing falls back to English.
        'nothing_head': 'لم يُفحص شيء.',
        'nothing_body': 'لا توجد منصّة مقبولة تستطيع الإجابة عن هذا النوع من المعرّفات، فلم يسأل الفحص أحدًا. والتقرير الفارغ هنا ليس نتيجة سلبية.',
        'waiting': 'مستني أول الإجابات...',
        'connected': 'متّصل.',
        'connected_waiting': 'متّصل. مستني الفحص اللي بعده يخلص.',
        'hiccup': 'اتقطعت لحظة، بنحاول تاني...',
        'lost': 'الاتصال بالسيرفر اتقطع. آخر النتايج ظاهرة تحت.',
        'stale': 'مفيش تحديث من {s} ثانية. الأرقام ممكن تكون ورا، والتشغيل ممكن يكون لسه شغال.',
        'finished_note': 'التشغيل خلص. الأرقام النهائية اتقرت من السجل المحفوظ.',
        'none_yet': 'مفيش لحد دلوقتي',
        'pill_running': 'بيفحص', 'pill_completed': 'خلص', 'pill_cancelled': 'جزئي: اتلغى',
        'pill_failed': 'فشل', 'pill_pending': 'مابدأش',
        'ended_complete': 'الفحص خلص: {ok} ردّوا، {bad} ماقدرناش نتحقق منهم أو ماخلصوش، من {total_phrase}.',
        'ended_early': 'التشغيل وقف بدري: ',
        'banner_noanswer_one': 'خلص، بس فحص واحد ماردّش.',
        'banner_noanswer_other': 'خلص، بس {bad} فحوص ماردّتش.',
        'banner_noanswer_body': '{failed} فشلوا، {interrupted} اتقطعوا، {cancelled} اتلغوا. دي مش نتايج سلبية.',
        'banner_early': 'التشغيل وقف بدري. النتايج جزئية.',
        'banner_notneg': ' دي مش نتايج سلبية.',
        # Four forms, picked by the same rule as plural(): one, two, three to ten, eleven and up.
        'check_forms': ['فحص واحد', 'فحصان', 'فحوص', 'فحصًا'],
    },
    "def_found_t": 'موجود',
    "def_found_d": 'المنصّة ردت بالشكل اللي قواعدها بتعتبره حساب موجود. الصف بيلينك على الدليل.',
    "def_not_found_t": 'مش موجود',
    "def_not_found_d": 'المنصّة ردت بالشكل اللي قواعدها بتعتبره مفيش حساب. ده صحيح على المنصّة دي، في الوقت ده.',
    "def_cnc_t": 'مش قادر أتحقق',
    "def_cnc_d": 'الفحص فشل، أو اترفض، أو كان ملتبس. مش نعم ومش لا، وعمره ما بيتحسب "مش موجود".',
    "def_notasked_t": 'لم يُسأل',
    "def_notasked_d": 'المنصّة اللي مش قادرة ترد على النوع ده من المعرّفات، أو اللي ماتختارتش، مابتبعتلهاش أي طلب. صف ناقص معناه إن مفيش سؤال اتبعت.',
    "def_conf_t": 'درجة الثقة',
    "def_conf_d": 'قوة الدليل ورا النتيجة الواحدة. مش احتمال إن الحسابين بتوع نفس الشخص.',
    "def_operator_t": 'المشغّل',
    "def_operator_d": 'الاسم اللي اتكتب وقت إنشاء التحقيق. مفيش تحقّق من الهوية لحد دلوقتي، فهو اسم بيقوله بنفسه.',
    "asked_by": 'سألها',
    "audit_trail": 'سجل الإجراءات',
    "banner_cancelled_html": '<strong>اتلغى قبل ما يخلص.</strong> الفحوصات اللي ماتعملتش ناقصة، مش سلبية. متقراش الفراغ اللي تحت على إنه "مش موجود".',
    "banner_failed_html": '<strong>التشغيل فشل.</strong> النتايج جزئية. متقراش الفراغ اللي تحت على إنه "مش موجود".',
    "banner_pending_html": '<strong>ماتشغّلش أصلًا.</strong> مفيش أي حاجة اتبعتت. مفيش نتايج، والقايمة الفاضية مش نتيجة سلبية.',
    "banner_running_html": '<strong>لسه شغال.</strong> اللي تحت هو اللي خلص لحد دلوقتي.',
    "banner_watch_live": 'تابع مباشرة',
    "chip_all": 'الكل',
    "col_http": 'HTTP',
    "col_status": 'الحالة',
    "cov_unknown": 'المحرك مش قادر يطلّع أعداد التشغيل ده، فالتغطية مجهولة. مفتش إنه غطّى كل حاجة.',
    "crumb_history": 'السجل',
    "email_help": 'اللي بيظهره العنوان ونطاقه. ده مش بحث عن حسابات.',
    "email_mx_host": 'السيرفر',
    "email_mx_priority": 'الأولوية',
    "extras_domain_help": 'السجلات اللي بينشرها نطاق البريد.',
    "extras_reg_help": 'بيانات تسجيل نطاق البريد.',
    "live_progress": 'التقدّم المباشر',
    # ---- the live screen, in this language: the page that shows a run while it goes
    "live_title": 'مباشر: {name}',
    "live_band_running_head": 'التشغيل شغال. النتايج جزئية لحد ما يخلص.',
    "live_band_running_body": 'الأعداد اللي ظاهرة هي اللي خلص لحد دلوقتي. الفحص اللي ماخلصش مش نتيجة سلبية.',
    "live_band_ended_head": 'التشغيل وقف بدري. النتايج جزئية.',
    "live_checked": 'اتفحص {done} من {total} فحص...',
    "live_running_checks": 'بيشغّل الفحوصات...',
    "live_finished": 'خلص: {done} من {total} فحص.',
    "live_no_estimate": 'بيعدّ الفحوصات اللي خلصت بس. مفيش تقدير للوقت لأن مفيش حاجة بتقيسه.',
    "live_proves_html": '<b>اللي بيثبته ده:</b> مفيش حاجة لسه. النتايج بتتحكم لما التشغيل يخلص. بص على التقرير.',
    "live_checks_progress": 'فحوصات خلصت',
    "live_stats": 'الفحوصات لحد دلوقتي',
    "live_answered": 'ردّوا',
    "live_interrupted": 'اتقطعوا',
    "live_cancelled": 'اتلغوا',
    "live_note_html": '«ردّوا» معناها إن المنصّة رجّعت رد ينفع. ده مش زي «موجود». اللي اتشال من الخطة: {skipped} أزواج. معرّفات ماتسألتش في أي مكان: {notasked}. آخر منصّة ردّت: {current}؛ ولما الفحوصات بتمشي مع بعض، دي مش كل اللي شغال دلوقتي.',
    "live_note_done_html": '«ردّوا» معناها إن المنصّة رجّعت رد ينفع. ده مش زي «موجود». اللي اتشال من الخطة: {skipped} أزواج. معرّفات ماتسألتش في أي مكان: {notasked}.',
    "live_none_yet": 'مفيش لحد دلوقتي',
    "live_waiting": 'مستني أول الإجابات...',
    "live_email_scope_note": 'الهدف إيميل، فالمنصّات اللي بتسأل يوزرنيم مش بتنطبق عليه. العنوان بيتسأل في Gravatar وفي مصدر التسريبات بس، وعشان كده التشغيل بيعدّ فحص واحد.',
    "live_checks_h": 'الفحوصات',
    "live_waiting_row": 'مستني',
    "live_nodetail": 'تفصيل كل فحص مش متاح من الـAPI لحد دلوقتي، فالشاشة دي بتعرض الأعداد بس.',
    "live_noscript": 'الجافاسكريبت مقفول. الصفحة دي بتعرض الأعداد وقت التحميل ومش هتتحدّث. اعمل ريفريش عشان تتحدّث.',
    "live_cnc_row": 'ماقدرناش نتحقق: {why}',
    "col_answer": 'الإجابة',
    "crumb_live": 'مباشر',
    "open_report": 'افتح التقرير',
    "nc_all_completed": 'مفيش. كل فحص في الطابور خلص.',
    "nc_all_requested": 'مفيش. طلب كل منصّة مسجّلة.',
    "nc_asked_nowhere": 'ماتسألش في أي مكان',
    "nc_asked_nowhere_phone": 'اتحلّل أوفلاين من الرقم نفسه، فمفيش منصّة اتسألت',
    "nc_counts_only": 'المحرك بيعدّ {failed} فشلوا، و{interrupted} اتقطعوا، و{cancelled} اتلغوا، بس مش قادر يسمّي المنصّات.',
    "nc_engine_reports": 'المحرك بيقول {n}.',
    "nc_every_asked": 'مفيش. كل معرّف اتسأل على منصّة واحدة على الأقل.',
    "nc_limited": 'اتحدّد بـ{list}. أي منصّة تانية ماتسألتش وملهاش صف.',
    "nc_naming_needs": 'تسميتهم محتاجة قايمة المنصّات المسجّلة، ومفيش مسار بيرجّعها لحد دلوقتي.',
    "nc_nochecks": 'فحوصات اتبعتت وماردّتش.',
    "nc_nodetail": 'تفصيل كل فحص مش متاح لحد دلوقتي.',
    "nc_not_asked": 'معرّفات مفيش منصّة قدرت تفحصها.',
    "nc_not_recorded": 'مش مسجّل.',
    "nc_plan_missing": 'سجل الخطة مش متاح (ماتشغّلش، أو سطر التدقيق بتاعه اتمسح مع تشغيل محذوف)، فمش ممكن يتسردوا.',
    "nc_skipped": 'أزواج اتشالت من الخطة.',
    "nc_skipped_api": 'الـAPI بيرجّع العدد بس.',
    "nc_unselected": 'منصّات التشغيل ده مطلبهاش.',
    "phone_help": 'اللي بيظهره الرقم نفسه. مفيش أي حاجة بتتبعت عشان كده: دي بيانات مرجعية أوفلاين عن التخصيص، مش استعلام على شركة الاتصالات ومش فحص وجود.',
    "rep_all_registered": 'كل منصّة مسجّلة',
    "rep_checks_queued": '{n} {noun} في الطابور',
    "rep_complete_line": 'الفحص خلص: {found} موجود، {cnc} مش قادر أتحقق، من {total} {checks}.',
    "rep_complete_line_nototal": 'الفحص خلص: {found} موجود، {cnc} مش قادر أتحقق.',
    "rep_covered": 'اللي التشغيل ده غطّاه',
    "rep_filter": 'فلتر النتايج',
    "rep_last_update": 'آخر تحديث',
    "rep_no_results": 'مفيش نتايج مخزّنة للتحقيق ده.',
    "rep_no_results_done": 'بص على "لم يُفحص" تحت عشان تفرّق بين بحث مالقيش حاجة وبحث ماتسألش أصلًا.',
    "rep_no_results_partial": 'التشغيل مش مكتمل، فده مش نتيجة سلبية.',
    "rep_nothing_group": 'مفيش حاجة في المجموعة دي.',
    "rep_partial_line": 'الأعداد دي بتغطي {n} نتيجة مخزّنة لحد دلوقتي. التشغيل ماخلصش نظيف، فهي حد أدنى.',
    "rep_platforms_req": 'المنصّات المطلوبة',
    "rep_results": 'النتايج',
    "rep_title": 'التقرير',
    "cnc_tag_unknown": 'جواب ملتبس',
    "cnc_tag_rate_limited": 'مرفوض: طلبات كثيرة',
    "cnc_tag_error": 'الطلب فشل',
    "home_h1_short": 'افحص اسم مستخدم أو بريد إلكتروني أو رقم هاتف.',
    "home_sub": 'بحث واحد على المواقع المفعّلة، النتايج مجمّعة، والتقرير محفوظ HTML أو PDF.',
    "home_options": 'الخيارات والموافقة',
    "stat_enabled": 'منصّة مفعّلة',
    "stat_catalog": 'في الكتالوج',
    "stat_states": 'حالة مسجّلة في المحرّك',
    "stat_identifiers": 'مصادر إيميل ورقم',
    "home_card1_t": 'سؤال واحد لكل منصّة',
    "home_card1_d": 'سؤال واحد لكل منصّة، من غير تخمين.',
    "home_card2_t": 'تلات حالات بس',
    "home_card2_d": 'كل منصّة بتتسأل مرة واحدة مباشرة.',
    "home_card3_t": 'كل خطوة متسجّلة',
    "home_card3_d": 'موجود، مش موجود، أو مش قادر أتحقق.',
    "home_states_h": 'معنى كل إجابة',
    "home_numbers_h": 'الأرقام',
    "method_lead": 'إزاي الفحص بيتخطّط وبيتسأل وبيتحكم وبيتسجّل. باختصار: مفيش استنتاج من شكل صفحة غريب.',
    "home_examples": '\u200eusername\u200e · \u200ename@mail.com\u200e · \u200e+201012345678\u200e',
    "lang_switch_to_ar": 'العربية',
    "lang_switch_to_en": 'English',
    "home_counts": '{sites} موقع، {categories} تصنيف، {enabled} مفعّلة',
    "home_card4_d": 'سجل لا يُعدّل، وتصدير بالهاش.',
    "stats_catalog_line": 'الفحص بيسأل {queried} من {sites} موقع في الكتالوج ({categories} تصنيف)؛ منهم {verified} متحقق منهم الفحص الذاتي.',
    "stats_coverage_scope": 'لوحة التغطية اللي تحت بتحسب حاجة تانية: تدقيق الاستبعاد بتاع المرحلة التالتة على {examined} منصّة، بتاريخ 2026-12-06. بتسجّل كل منصّة انتهت لإيه في التدقيق ده، مش الإجمالي الحالي.',
    "stat_scans_now": 'بيفحصها فعلًا',
    "home_strip_note": 'الفحص بيسأل بس المنصّات اللي اكتشافها متحقق، وشروطها بتسمح بالقراءة الآلية، وrobots.txt بيسمح بالمسار. الباقي متحقق بس مش بنسأله، والكتالوج هو الملف كله.',
    "stat_verified_unknown": 'غير معروف',
    "stat_verified": 'متحقق منها',
    "stat_catalog_total": 'إجمالي الكتالوج',
    "stat_categories": 'تصنيفات',
    "doc_stored_english": 'النص المسجّل بالإنجليزية',
}

#: The "what this does not cover" lists, keyed as in :data:`app.results.explain.MISSING`.
#: Same keys, same facts, written in Arabic rather than translated clause by clause.
MISSING = {
    "found_verified": (
        "لم يؤكّد مصدر ثانٍ مستقلّ المعرّف نفسه",
        "السجلّ يُظهر أن الحساب موجود، لا مَن يتحكّم به",
        "الحساب المحذوف يبدو كالحساب الحيّ حتى الفحص التالي",
    ),
    "found_indicator": (
        "سجلّ المنصّة نفسه لم يكن متاحًا لهذا الفحص",
        "الصفحة قد تكون هيكلًا عامًا أو صفحة مؤقّتة أو خطأ 404 ناعمًا",
        "ظهور المعرّف في صفحة لا يُثبت ملكيته",
    ),
    "not_found_verified": (
        "الغياب صحيح في وقت الفحص؛ وقد يُنشأ الحساب بعده",
        "لم يؤكّد مصدر ثانٍ هذا الغياب",
    ),
    "not_found_indicator": (
        "علامة الغياب لم تكن إشارة المنصّة الموثّقة",
        "المضيف يعطي الشكل نفسه لمسار غير موجود، فيبدو الرابط الخاطئ كالغياب",
        "الخطأ 404 الناعم والغياب الحقيقي يتشابهان على مستوى الصفحة",
    ),
    "rate_limited": (
        "لم يصل الفحص إلى جواب، فلم يُعرف شيء عن الحساب",
        "طلبت المنصّة الانتظار قبل محاولة أخرى",
    ),
    "error": (
        "فشل الطلب قبل أن تجيب المنصّة، فلم يُعرف شيء عن الحساب",
        "تعذّر الفحص ليس نتيجة سلبية",
    ),
    "unknown": (
        "لم يكن الجواب مما يقرأه الفاحص كدليل في أي من الاتجاهين",
        "قد يكون الحساب موجودًا؛ ولم يستطع هذا الفحص تحديد ذلك",
    ),
}
