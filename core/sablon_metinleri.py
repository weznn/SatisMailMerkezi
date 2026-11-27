"""Toplu mail için hazır metinler — Türkçe ve İngilizce dışındaki diller.

Her dilde iki amaç: "yeni" (yeni müşteri kazanımı) ve "geri" (eski müşteriyi geri kazanma).
{firma}, {son_urun}, {son_tarih} alanları alıcıya göre dolar; [ ] içindeki cümle bilgi yoksa çıkarılır.
Hitap (Sehr geehrter Herr ... / Dear ...) ve imza otomatik eklenir. Faaliyet alanı ({hizmetler}) kaynak listede
çoğunlukla İngilizce olduğundan bu dillerde kullanılmadı.
"""

EK_SABLONLAR = {
    "yeni": {
        "de": {"konu": "Plomben und Sicherheitssiegel für {firma}", "govde": (
            "ich schreibe Ihnen von Gökerplast – wir stellen seit 1988 Kunststoff- und Metallplomben her.\n\n"
            "Unsere manipulationssicheren Plomben werden an Feuerlöschern, Schalt- und Zählerschränken, Containern, "
            "Fahrzeugen und Transportbehältern eingesetzt – jedes unbefugte Öffnen ist sofort sichtbar.\n\n"
            "Wir produzieren im eigenen Werk mit kurzen Lieferzeiten und bieten individuellen Druck und Nummerierung "
            "(Logo, fortlaufende Nummern, Barcodes) an.\n\n"
            "Darf ich Ihnen unseren Katalog und einige kostenlose Muster zusenden? Antworten Sie einfach mit Ihrer "
            "Lieferadresse.\n\n"
            "Mit freundlichen Grüßen")},
        "fr": {"konu": "Scellés de sécurité pour {firma}", "govde": (
            "Je vous écris de la part de Gökerplast, fabricant de scellés de sécurité en plastique et en métal depuis "
            "1988.\n\n"
            "Nos scellés à preuve d'effraction sont utilisés sur les extincteurs, armoires électriques, compteurs, "
            "conteneurs et véhicules – toute ouverture non autorisée est visible immédiatement.\n\n"
            "Nous fabriquons dans notre propre usine avec des délais courts et proposons l'impression et la "
            "numérotation personnalisées (logo, numéros séquentiels, codes-barres).\n\n"
            "Souhaitez-vous recevoir notre catalogue et quelques échantillons gratuits ? Il vous suffit de répondre "
            "avec votre adresse de livraison.\n\n"
            "Bien cordialement,")},
        "es": {"konu": "Precintos de seguridad para {firma}", "govde": (
            "Le escribo desde Gökerplast, fabricante de precintos de seguridad de plástico y metal desde 1988.\n\n"
            "Nuestros precintos inviolables se utilizan en extintores, cuadros eléctricos, contadores, contenedores y "
            "vehículos: cualquier apertura no autorizada se detecta a simple vista.\n\n"
            "Fabricamos en nuestra propia planta con plazos de entrega cortos y ofrecemos impresión y numeración "
            "personalizadas (logotipo, numeración correlativa, códigos de barras).\n\n"
            "¿Le gustaría recibir nuestro catálogo y algunas muestras gratuitas? Solo tiene que responder con su "
            "dirección de entrega.\n\n"
            "Un cordial saludo,")},
        "it": {"konu": "Sigilli di sicurezza per {firma}", "govde": (
            "Le scrivo da Gökerplast, produttore di sigilli di sicurezza in plastica e metallo dal 1988.\n\n"
            "I nostri sigilli antimanomissione sono utilizzati su estintori, quadri elettrici, contatori, container e "
            "veicoli: ogni apertura non autorizzata è subito evidente.\n\n"
            "Produciamo nel nostro stabilimento con tempi di consegna brevi e offriamo stampa e numerazione "
            "personalizzate (logo, numerazione progressiva, codici a barre).\n\n"
            "Desidera ricevere il nostro catalogo e alcuni campioni gratuiti? Basta rispondere indicando l'indirizzo "
            "di consegna.\n\n"
            "Cordiali saluti,")},
        "pt": {"konu": "Selos de segurança para {firma}", "govde": (
            "Escrevo-lhe da Gökerplast, fabricante de selos de segurança em plástico e metal desde 1988.\n\n"
            "Os nossos selos invioláveis são utilizados em extintores, quadros elétricos, contadores, contentores e "
            "veículos – qualquer abertura não autorizada fica imediatamente visível.\n\n"
            "Produzimos na nossa própria fábrica com prazos de entrega curtos e oferecemos impressão e numeração "
            "personalizadas (logótipo, numeração sequencial, códigos de barras).\n\n"
            "Gostaria de receber o nosso catálogo e algumas amostras gratuitas? Basta responder com a morada de "
            "entrega.\n\n"
            "Com os melhores cumprimentos,")},
        "nl": {"konu": "Veiligheidszegels voor {firma}", "govde": (
            "Ik schrijf u namens Gökerplast, sinds 1988 producent van kunststof en metalen veiligheidszegels.\n\n"
            "Onze manipulatiebestendige zegels worden gebruikt op brandblussers, schakel- en meterkasten, containers "
            "en voertuigen – elke ongeoorloofde opening is direct zichtbaar.\n\n"
            "Wij produceren in eigen fabriek met korte levertijden en bieden bedrukking en nummering op maat (logo, "
            "doorlopende nummers, barcodes).\n\n"
            "Mag ik u onze catalogus en enkele gratis monsters toesturen? Antwoord gewoon met uw afleveradres.\n\n"
            "Met vriendelijke groet,")},
        "pl": {"konu": "Plomby zabezpieczające dla {firma}", "govde": (
            "Piszę z firmy Gökerplast – od 1988 roku produkujemy plastikowe i metalowe plomby zabezpieczające.\n\n"
            "Nasze plomby są stosowane na gaśnicach, rozdzielnicach, licznikach, kontenerach i pojazdach – każde "
            "nieuprawnione otwarcie jest od razu widoczne.\n\n"
            "Produkujemy we własnym zakładzie, z krótkim czasem realizacji, oferujemy nadruk i numerację na "
            "zamówienie (logo, numeracja kolejna, kody kreskowe).\n\n"
            "Czy mogę przesłać Państwu nasz katalog i kilka bezpłatnych próbek? Wystarczy odpisać, podając adres "
            "dostawy.\n\n"
            "Z wyrazami szacunku")},
        "ro": {"konu": "Sigilii de securitate pentru {firma}", "govde": (
            "Vă scriu din partea Gökerplast, producător de sigilii de securitate din plastic și metal din 1988.\n\n"
            "Sigiliile noastre sunt folosite la extinctoare, tablouri electrice, contoare, containere și vehicule – "
            "orice deschidere neautorizată este vizibilă imediat.\n\n"
            "Producem în fabrica proprie, cu termene de livrare scurte, și oferim imprimare și numerotare "
            "personalizate (logo, numere consecutive, coduri de bare).\n\n"
            "Doriți să vă trimit catalogul nostru și câteva mostre gratuite? Este suficient să răspundeți cu adresa "
            "de livrare.\n\n"
            "Cu stimă,")},
        "ru": {"konu": "Пломбы и защитные устройства для {firma}", "govde": (
            "Пишу вам от компании Gökerplast – с 1988 года мы производим пластиковые и металлические пломбы.\n\n"
            "Наши индикаторные пломбы используются на огнетушителях, электрощитах, счётчиках, контейнерах и "
            "транспорте – любое несанкционированное вскрытие сразу заметно.\n\n"
            "Мы производим на собственном заводе в короткие сроки и предлагаем нанесение логотипа, сквозную "
            "нумерацию и штрихкоды.\n\n"
            "Могу ли я отправить вам наш каталог и бесплатные образцы? Просто ответьте на это письмо, указав адрес "
            "доставки.\n\n"
            "С уважением,")},
        "uk": {"konu": "Пломби та захисні пристрої для {firma}", "govde": (
            "Пишу вам від компанії Gökerplast – з 1988 року ми виробляємо пластикові та металеві пломби.\n\n"
            "Наші індикаторні пломби використовуються на вогнегасниках, електрощитах, лічильниках, контейнерах і "
            "транспорті – будь-яке несанкціоноване відкриття одразу помітне.\n\n"
            "Ми виробляємо на власному заводі у стислі терміни та пропонуємо нанесення логотипу, наскрізну "
            "нумерацію і штрихкоди.\n\n"
            "Чи можу я надіслати вам наш каталог і безкоштовні зразки? Просто дайте відповідь на цей лист, вказавши "
            "адресу доставки.\n\n"
            "З повагою,")},
        "ar": {"konu": "أختام أمان لشركة {firma}", "govde": (
            "أكتب إليكم من شركة Gökerplast، المتخصصة في تصنيع أختام الأمان البلاستيكية والمعدنية منذ عام 1988.\n\n"
            "تُستخدم أختامنا المقاومة للعبث على طفايات الحريق ولوحات الكهرباء والعدادات والحاويات والمركبات، "
            "بحيث يظهر أي فتح غير مصرح به على الفور.\n\n"
            "نصنع في مصنعنا الخاص بمدة توريد قصيرة، ونوفر الطباعة والترقيم حسب الطلب (الشعار، أرقام متسلسلة، "
            "باركود).\n\n"
            "هل تودون أن نرسل لكم الكتالوج وبعض العينات المجانية؟ يكفي الرد على هذه الرسالة مع عنوان التسليم.\n\n"
            "مع أطيب التحيات،")},
        "az": {"konu": "{firma} üçün təhlükəsizlik plombları", "govde": (
            "Sizə 1988-ci ildən plastik və metal təhlükəsizlik plombları istehsal edən Gökerplast şirkətindən "
            "yazıram.\n\n"
            "Plomblarımız yanğınsöndürənlərdə, elektrik lövhələrində, sayğaclarda, konteynerlərdə və nəqliyyat "
            "vasitələrində istifadə olunur – icazəsiz açılma dərhal görünür.\n\n"
            "Öz zavodumuzda qısa müddətdə istehsal edir, loqo, ardıcıl nömrə və barkod çapı ilə xüsusi plomblar "
            "hazırlayırıq.\n\n"
            "Kataloqumuzu və bir neçə pulsuz nümunəni göndərməyimi istəyərdinizmi? Çatdırılma ünvanınızı yazmağınız "
            "kifayətdir.\n\n"
            "Hörmətlə,")},
    },
    "geri": {
        "de": {"konu": "Gökerplast – neue Plombenbedarfe bei {firma}?", "govde": (
            "[Ihre letzte Bestellung bei uns war {son_urun} im {son_tarih}. ]Wir haben schon länger nicht mehr "
            "zusammengearbeitet, und ich wollte nachfragen, ob wir Sie wieder unterstützen können.\n\n"
            "Inzwischen haben wir unser Sortiment erweitert, die Lieferzeiten verkürzt und bieten bedruckte und "
            "nummerierte Plomben zu attraktiven Preisen an.\n\n"
            "Wenn Sie aktuell Bedarf haben, senden Sie uns einfach Modell und Menge – Sie erhalten Preis und "
            "Lieferzeit noch am selben Tag.\n\n"
            "Mit freundlichen Grüßen")},
        "fr": {"konu": "Gökerplast – vos besoins en scellés chez {firma}", "govde": (
            "[Votre dernière commande chez nous était {son_urun} en {son_tarih}. ]Cela fait un moment que nous "
            "n'avons pas travaillé ensemble et je souhaitais savoir si nous pouvons à nouveau vous aider.\n\n"
            "Depuis, nous avons élargi notre gamme, réduit nos délais et proposons des scellés imprimés et numérotés "
            "à des prix compétitifs.\n\n"
            "Si vous avez un besoin prochainement, indiquez-nous simplement le modèle et la quantité : vous recevrez "
            "prix et délai le jour même.\n\n"
            "Bien cordialement,")},
        "es": {"konu": "Gökerplast – nuevas necesidades de precintos en {firma}", "govde": (
            "[Su último pedido con nosotros fue {son_urun} en {son_tarih}. ]Hace tiempo que no trabajamos juntos y "
            "quería saber si podemos volver a ayudarles.\n\n"
            "Desde entonces hemos ampliado nuestra gama, reducido los plazos de entrega y ofrecemos precintos "
            "impresos y numerados a precios competitivos.\n\n"
            "Si tienen alguna necesidad próxima, envíennos el modelo y la cantidad y les enviaremos precio y plazo "
            "el mismo día.\n\n"
            "Un cordial saludo,")},
        "it": {"konu": "Gökerplast – nuove esigenze di sigilli per {firma}", "govde": (
            "[Il vostro ultimo ordine con noi è stato {son_urun} a {son_tarih}. ]È passato un po' di tempo dalla "
            "nostra ultima collaborazione e volevo chiederle se possiamo esservi nuovamente utili.\n\n"
            "Nel frattempo abbiamo ampliato la gamma, ridotto i tempi di consegna e offriamo sigilli stampati e "
            "numerati a prezzi competitivi.\n\n"
            "Se avete un fabbisogno a breve, indicateci modello e quantità: riceverete prezzo e tempi di consegna "
            "in giornata.\n\n"
            "Cordiali saluti,")},
        "pt": {"konu": "Gökerplast – novas necessidades de selos na {firma}", "govde": (
            "[A vossa última encomenda connosco foi {son_urun} em {son_tarih}. ]Há algum tempo que não trabalhamos "
            "juntos e gostaria de saber se podemos voltar a ajudar.\n\n"
            "Entretanto alargámos a nossa gama, reduzimos os prazos de entrega e oferecemos selos impressos e "
            "numerados a preços competitivos.\n\n"
            "Se tiverem alguma necessidade em breve, indiquem-nos o modelo e a quantidade – enviamos preço e prazo "
            "no mesmo dia.\n\n"
            "Com os melhores cumprimentos,")},
        "nl": {"konu": "Gökerplast – nieuwe behoefte aan zegels bij {firma}?", "govde": (
            "[Uw laatste bestelling bij ons was {son_urun} in {son_tarih}. ]We hebben al een tijd niet meer "
            "samengewerkt en ik wilde vragen of we u weer kunnen helpen.\n\n"
            "Inmiddels hebben we ons assortiment uitgebreid, de levertijden verkort en bieden we bedrukte en "
            "genummerde zegels tegen scherpe prijzen.\n\n"
            "Heeft u binnenkort behoefte? Stuur ons gewoon model en aantal – u ontvangt prijs en levertijd dezelfde "
            "dag.\n\n"
            "Met vriendelijke groet,")},
        "pl": {"konu": "Gökerplast – nowe zapotrzebowanie na plomby w {firma}?", "govde": (
            "[Ostatnie zamówienie u nas to {son_urun} z {son_tarih}. ]Od dłuższego czasu nie współpracowaliśmy i "
            "chciałem zapytać, czy możemy ponownie Państwu pomóc.\n\n"
            "W tym czasie poszerzyliśmy ofertę, skróciliśmy terminy dostaw i oferujemy plomby z nadrukiem i "
            "numeracją w atrakcyjnych cenach.\n\n"
            "Jeśli mają Państwo zapotrzebowanie, wystarczy podać model i ilość – cenę i termin prześlemy tego samego "
            "dnia.\n\n"
            "Z wyrazami szacunku")},
        "ro": {"konu": "Gökerplast – noi necesități de sigilii la {firma}?", "govde": (
            "[Ultima dumneavoastră comandă la noi a fost {son_urun} în {son_tarih}. ]Nu am mai colaborat de ceva "
            "vreme și am vrut să vă întreb dacă vă putem ajuta din nou.\n\n"
            "Între timp ne-am extins gama, am redus termenele de livrare și oferim sigilii imprimate și numerotate "
            "la prețuri competitive.\n\n"
            "Dacă aveți nevoie în curând, trimiteți-ne modelul și cantitatea – primiți prețul și termenul în aceeași "
            "zi.\n\n"
            "Cu stimă,")},
        "ru": {"konu": "Gökerplast – потребность в пломбах для {firma}", "govde": (
            "[Ваш последний заказ у нас – {son_urun}, {son_tarih}. ]Мы давно не работали вместе, и я хотел узнать, "
            "можем ли мы снова быть вам полезны.\n\n"
            "За это время мы расширили ассортимент, сократили сроки поставки и предлагаем пломбы с логотипом и "
            "нумерацией по выгодным ценам.\n\n"
            "Если у вас есть потребность, просто напишите модель и количество – цену и срок пришлём в тот же день.\n\n"
            "С уважением,")},
        "uk": {"konu": "Gökerplast – потреба в пломбах для {firma}", "govde": (
            "[Ваше останнє замовлення у нас – {son_urun}, {son_tarih}. ]Ми давно не співпрацювали, і я хотів "
            "дізнатися, чи можемо ми знову бути вам корисними.\n\n"
            "За цей час ми розширили асортимент, скоротили терміни поставки та пропонуємо пломби з логотипом і "
            "нумерацією за вигідними цінами.\n\n"
            "Якщо у вас є потреба, просто напишіть модель і кількість – ціну та термін надішлемо того ж дня.\n\n"
            "З повагою,")},
        "ar": {"konu": "Gökerplast – احتياجاتكم الجديدة من الأختام لدى {firma}", "govde": (
            "[كان آخر طلب لكم لدينا {son_urun} بتاريخ {son_tarih}. ]مضى بعض الوقت منذ تعاملنا الأخير، وأردت "
            "الاستفسار عما إذا كان بإمكاننا خدمتكم مجددًا.\n\n"
            "خلال هذه الفترة وسّعنا مجموعة منتجاتنا وقلّصنا مدة التوريد، ونوفر أختامًا مطبوعة ومرقّمة بأسعار "
            "منافسة.\n\n"
            "إذا كانت لديكم حاجة قريبة، يكفي أن ترسلوا الطراز والكمية وسنرسل لكم السعر ومدة التوريد في اليوم "
            "نفسه.\n\n"
            "مع أطيب التحيات،")},
        "az": {"konu": "Gökerplast – {firma} üçün yeni plomb ehtiyacları", "govde": (
            "[Bizdən son sifarişiniz {son_tarih} tarixində {son_urun} olub. ]Bir müddətdir birlikdə işləmirik və "
            "yenidən sizə dəstək ola biləcəyimizi soruşmaq istədim.\n\n"
            "Bu müddətdə məhsul çeşidimizi genişləndirdik, çatdırılma müddətini qısaltdıq və loqolu, nömrəli "
            "plombları sərfəli qiymətlərlə təklif edirik.\n\n"
            "Yaxın vaxtda ehtiyacınız olarsa, model və miqdarı yazmağınız kifayətdir – qiymət və müddəti həmin gün "
            "göndəririk.\n\n"
            "Hörmətlə,")},
    },
}
