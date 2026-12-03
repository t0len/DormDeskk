from pathlib import Path
import ast
import polib

root = Path('apps/residency')
if not (root / 'models.py').exists():
    raise SystemExit('Run from DormDeskk project root')
rows = '''Студент|Student|Студент
Желаемый корпус|Preferred building|Қалаған жатақхана
Желаемый тип комнаты|Preferred room type|Қалаған бөлме түрі
Комментарий|Comment|Түсініктеме
Статус|Status|Мәртебе
Кто рассмотрел|Reviewed by|Қарастырған қызметкер
Дата рассмотрения|Review date|Қарастыру күні
Причина отказа|Rejection reason|Бас тарту себебі
Заявка на заселение|Housing application|Жатақханаға орналасу өтініші
Заявки на заселение|Housing applications|Жатақханаға орналасу өтініштері
У вас уже есть активная заявка на рассмотрении.|You already have a pending housing application.|Сіздің қарастырылып жатқан өтінішіңіз бар.
Укажите причину отказа по заявке.|A rejection reason is required.|Бас тарту себебін көрсетіңіз.
Место|Bed|Төсек орны
Заявка|Application|Өтініш
Дата начала|Start date|Басталу күні
Плановая дата выезда|Planned end date|Жоспарланған шығу күні
Фактическая дата выезда|Actual end date|Нақты шығу күні
Статус заселения|Residency status|Тұру мәртебесі
Заселение|Residency|Орналасу
Заселения|Residencies|Орналасулар
Плановая дата выезда должна быть позже даты начала.|The planned end date must be after the start date.|Жоспарланған шығу күні басталу күнінен кейін болуы керек.
У этого студента уже есть активное заселение.|The student already has an active residency.|Студенттің белсенді тұру жазбасы бар.
Нельзя заселить на место, снятое с эксплуатации.|The selected bed is unavailable.|Таңдалған төсек орны қолжетімсіз.
На это место уже есть активное пересекающееся по датам заселение.|The bed has an overlapping active residency.|Бұл төсек орнында мерзімі қабаттасатын белсенді тұру жазбасы бар.
При выселении необходимо указать фактическую дату выезда.|The actual end date is required when moving out.|Шыққан кезде нақты шығу күнін көрсету қажет.
Старый статус|Old status|Алдыңғы мәртебе
Новый статус|New status|Жаңа мәртебе
Кто изменил|Changed by|Өзгерткен қызметкер
Лог статуса заявки|Application status log|Өтініш мәртебесінің журналы
Логи статусов заявок|Application status logs|Өтініш мәртебелерінің журналдары
На рассмотрении|Pending|Қарастырылуда
Одобрена|Approved|Мақұлданды
Отклонена|Rejected|Қабылданбады
Отменена студентом|Cancelled by student|Студент бас тартты
Активно (заселен)|Active|Белсенді
Выселен|Ended|Аяқталды
Двухместная|Double room|Екі орындық бөлме
Трехместная|Triple room|Үш орындық бөлме
Четырехместная|Quad room|Төрт орындық бөлме
Чужую заявку отменить нельзя.|You cannot cancel another student's application.|Басқа студенттің өтінішін тоқтата алмайсыз.
Можно отменить только заявку в статусе 'На рассмотрении'.|Only pending applications can be cancelled.|Тек қарастырылып жатқан өтінішті тоқтатуға болады.
Одобрить выбранные заявки|Approve selected applications|Таңдалған өтініштерді мақұлдау
Отклонить выбранные заявки|Reject selected applications|Таңдалған өтініштерді қабылдамау
Отклонено комендантом через панель управления.|Rejected by the commandant through the admin panel.|Комендант әкімшілік панелі арқылы қабылдамады.
Выселить выбранных студентов (завершить заселение)|Move out selected students|Таңдалған студенттердің тұруын аяқтау
'''
extra = '''Applications can only be submitted to active buildings.|Заявки можно подавать только в действующие корпуса.|Өтінішті тек жұмыс істеп тұрған жатақханаға беруге болады.
Only pending applications can be updated.|Можно изменять только заявки на рассмотрении.|Тек қарастырылып жатқан өтінішті өзгертуге болады.
Only pending applications can be processed.|Можно обработать только заявки на рассмотрении.|Тек қарастырылып жатқан өтінішті өңдеуге болады.
Access denied.|Доступ запрещён.|Қолжетімділікке тыйым салынған.
Only approved applications can receive a bed.|Место назначается только по одобренной заявке.|Төсек орны тек мақұлданған өтінішке тағайындалады.
This application already has a residency.|По этой заявке уже есть заселение.|Бұл өтініш бойынша орналасу жазбасы бар.
The selected bed does not exist.|Выбранное место не существует.|Таңдалған төсек орны жоқ.
The bed must belong to the requested building.|Место должно находиться в выбранном корпусе.|Төсек орны таңдалған жатақханада болуы керек.
The building is not active.|Корпус не действует.|Жатақхана жұмыс істемейді.
The room type does not match the application.|Тип комнаты не соответствует заявке.|Бөлме түрі өтінішке сәйкес емес.
Invalid residency date range.|Некорректный период проживания.|Тұру мерзімі дұрыс емес.
The selected bed already has an active residency.|На выбранном месте уже есть активное заселение.|Таңдалған төсек орнында белсенді тұру жазбасы бар.
Only active residencies can be ended.|Завершить можно только активное заселение.|Тек белсенді тұру жазбасын аяқтауға болады.
The actual end date cannot be before the start date.|Фактическая дата выезда не может быть раньше даты начала.|Нақты шығу күні басталу күнінен бұрын болмауы керек.
The move-out date cannot be in the future.|Дата выезда не может быть в будущем.|Шығу күні болашақта болмауы керек.
No active residency found.|Активное заселение не найдено.|Белсенді тұру жазбасы табылмады.
Housing application approved|Заявка на заселение одобрена|Орналасу өтініші мақұлданды
Your housing application for %(building)s has been approved.|Ваша заявка на заселение в %(building)s одобрена.|%(building)s жатақханасына орналасу өтінішіңіз мақұлданды.
Housing application rejected|Заявка на заселение отклонена|Орналасу өтініші қабылданбады
Your housing application has been rejected. Reason: %(reason)s|Ваша заявка отклонена. Причина: %(reason)s|Өтінішіңіз қабылданбады. Себебі: %(reason)s
Dormitory residency completed|Проживание в общежитии завершено|Жатақханада тұру аяқталды
Your dormitory residency ended on %(date)s.|Ваше проживание в общежитии завершено %(date)s.|Жатақханада тұру мерзіміңіз %(date)s күні аяқталды.
Overdue dormitory residency|Просроченное заселение|Тұру мерзімі өтіп кеткен
Student %(student)s has an overdue residency in %(building)s. Planned end date: %(date)s.|У студента %(student)s истёк срок проживания в %(building)s. Плановая дата выезда: %(date)s.|%(student)s студентінің %(building)s жатақханасында тұру мерзімі өтті. Жоспарланған шығу күні: %(date)s.
'''
source = {}
translations = {}
for line in rows.strip().splitlines():
    ru,en,kk = line.split('|')
    source[ru] = en
    translations[en] = (ru,kk)
for line in extra.strip().splitlines():
    en,ru,kk = line.split('|')
    translations[en] = (ru,kk)
for filename in ('models.py','constants.py','views.py','admin.py'):
    p = root / filename
    text = p.read_text(encoding='utf-8-sig')
    tree = ast.parse(text)
    changes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value,str) and node.value in source:
            old = ast.get_source_segment(text,node)
            if old:
                changes.append((old, '_(' + repr(source[node.value]) + ')'))
    for old,new in sorted(set(changes),key=lambda pair:len(pair[0]),reverse=True):
        text = text.replace(old,new)
    if changes and 'from django.utils.translation import gettext_lazy as _' not in text:
        lines = text.splitlines(keepends=True)
        idx = 1 if lines and lines[0].startswith('from __future__') else 0
        lines.insert(idx,'\nfrom django.utils.translation import gettext_lazy as _\n')
        text = ''.join(lines)
    ast.parse(text)
    p.write_text(text,encoding='utf-8')
# Extract actual gettext calls to generate matching catalogs.
messages = {}
for p in root.glob('*.py'):
    for node in ast.walk(ast.parse(p.read_text(encoding='utf-8-sig'))):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id == '_' and node.args and isinstance(node.args[0],ast.Constant) and isinstance(node.args[0].value,str):
            messages.setdefault(node.args[0].value,[]).append((p.name,str(node.lineno)))
for lang in ('en','ru','kk'):
    folder = root / 'locale' / lang / 'LC_MESSAGES'
    folder.mkdir(parents=True,exist_ok=True)
    po = polib.POFile()
    po.metadata = {'Project-Id-Version':'DormDesk Residency','Language':lang,'Content-Type':'text/plain; charset=UTF-8','Content-Transfer-Encoding':'8bit'}
    for msg, refs in sorted(messages.items()):
        pair = translations.get(msg, ('',''))
        po.append(polib.POEntry(msgid=msg,msgstr=msg if lang=='en' else pair[0 if lang=='ru' else 1],occurrences=refs))
    po.save(str(folder/'django.po'))
    po.save_as_mofile(str(folder/'django.mo'))
    print(lang, len(po), 'messages;',len(po.untranslated_entries()),'untranslated')
print('Done. Review git diff and run tests.')


