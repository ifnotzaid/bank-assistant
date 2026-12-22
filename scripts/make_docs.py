"""Generate the synthetic document set for the fictional "Erguvan Bank".

Every document here is invented for this project. Erguvan Bank is not a real
bank, and the rates, fees and addresses are made up. Each file carries a
banner saying so.

Run with:  uv run python scripts/make_docs.py
Output:    data/docs/*.pdf, *.docx, *.xlsx
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "docs"

BANNER_TR = (
    "SENTETİK ÖRNEK BELGE: Bu belge kurgusal Erguvan Bank A.Ş. için hazırlanmıştır. "
    "Gerçek bir kuruma ait değildir; oranlar, ücretler ve adresler örnek amaçlıdır."
)
BANNER_EN = (
    "SYNTHETIC SAMPLE DOCUMENT: written for the fictional Erguvan Bank. It does not "
    "belong to any real institution; rates, fees and addresses are examples."
)

# ---------------------------------------------------------------------------
# Shared numbers. The fee schedule, the loan guide and the card agreement all
# read from here so the documents agree with each other.
# ---------------------------------------------------------------------------

CARD_FEES = {"Classic": 750, "Gold": 1450, "Platinum": 2900}
BSMV_LOAN = 0.15
KKDF_LOAN = 0.15
PERSONAL_RATES = [(3, 12, 3.49), (13, 24, 3.59), (25, 36, 3.69)]
VEHICLE_RATES = [(3, 24, 3.29), (25, 48, 3.39)]
HOUSING_RATES = [(12, 60, 2.79), (61, 120, 2.89)]


def annuity(principal: float, monthly_rate: float, months: int) -> float:
    return principal * monthly_rate / (1 - (1 + monthly_rate) ** -months)


def tr_money(x: float) -> str:
    """Format 12345.6 as 12.345,60 (Turkish style)."""
    s = f"{x:,.2f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


# ---------------------------------------------------------------------------
# PDF documents
# ---------------------------------------------------------------------------

CARD_AGREEMENT = {
    "file": "kredi-karti-sozlesmesi.pdf",
    "title": "Erguvan Bank Bireysel Kredi Kartı Sözleşmesi",
    "subtitle": "Temel Hükümler ve Ücret Bilgileri (2026)",
    "banner": BANNER_TR,
    "lang": "tr",
    "sections": [
        ("1. Taraflar ve Sözleşmenin Konusu", [
            "Bu sözleşme, Erguvan Bank A.Ş. (\"Banka\") ile kredi kartı başvurusu onaylanan gerçek kişi "
            "(\"Kart Hamili\") arasında, bireysel kredi kartının kullanımına ilişkin hak ve yükümlülükleri düzenler.",
            "Sözleşme, Kart Hamilinin kartı teslim aldığı tarihte yürürlüğe girer ve süresizdir. Kart üzerinde yazan "
            "son kullanma tarihinde kart, Banka tarafından ücretsiz olarak yenilenir.",
        ]),
        ("2. Kart Limiti", [
            "Kart limiti, Kart Hamilinin beyan ettiği ve belgelediği aylık net gelir ile Kredi Kayıt Bürosu (KKB) "
            "kayıtları dikkate alınarak belirlenir.",
            "Kart Hamilinin tüm bankalardaki toplam kredi kartı limiti, kartın kullanıldığı ilk yıl içinde aylık net "
            "gelirinin 2 katını, sonraki yıllarda ise 4 katını aşamaz.",
            "Limit artırım talepleri mobil uygulama, internet şubesi veya şubeler aracılığıyla yapılabilir. Banka, "
            "Kart Hamilinin açık onayı olmadan limiti artıramaz; ancak risk değerlendirmesi sonucunda limiti "
            "yazılı bildirimle azaltabilir.",
        ]),
        ("3. Yıllık Kart Ücreti", [
            f"Classic kart için yıllık kart ücreti {tr_money(CARD_FEES['Classic'])} TL, Gold kart için "
            f"{tr_money(CARD_FEES['Gold'])} TL, Platinum kart için {tr_money(CARD_FEES['Platinum'])} TL'dir. "
            "Ücretlere %5 BSMV dahildir.",
            "Yıllık kart ücreti, kartın teslim alındığı ayı izleyen ilk hesap özetine yansıtılır. Kart Hamili kartını "
            "iptal ederse, ödenmiş yıllık ücretin kalan aylara düşen kısmı orantılı olarak iade edilir.",
            "Kart Hamili, yıllık kart ücreti alınmayan ve yalnızca temel özellikleri içeren ücretsiz kart seçeneğine "
            "geçiş talep etme hakkına sahiptir.",
        ]),
        ("4. Faiz Oranları", [
            "Türk lirası cinsinden işlemler için aylık akdi faiz oranı %4,25, aylık gecikme faiz oranı %4,55'tir. "
            "Bu oranlar, Türkiye Cumhuriyet Merkez Bankası tarafından ilan edilen azami oranları aşamaz.",
            "Dönem borcunun tamamı son ödeme tarihine kadar ödenirse faiz uygulanmaz. Dönem borcunun bir kısmı "
            "ödenirse, ödenmeyen tutara akdi faiz; asgari ödeme tutarının ödenmeyen kısmına ise gecikme faizi uygulanır.",
            "Faiz tutarları üzerinden %15 BSMV ve %15 KKDF hesaplanarak hesap özetine yansıtılır.",
        ]),
        ("5. Nakit Avans", [
            "Kart Hamili, nakit avans limiti dahilinde ATM'lerden veya şubelerden nakit çekebilir. Nakit avans "
            "işlemlerine çekim tarihinden itibaren aylık %4,25 akdi faiz uygulanır.",
            "Her nakit avans işleminde işlem tutarının %1'i oranında, en az 25,00 TL nakit avans ücreti alınır. "
            "Taksitli nakit avans en fazla 12 ay vadeli olarak kullandırılabilir.",
        ]),
        ("6. Hesap Kesim Tarihi, Son Ödeme Tarihi ve Asgari Ödeme", [
            "Hesap özeti her ay Kart Hamilinin seçtiği hesap kesim tarihinde düzenlenir. Son ödeme tarihi, hesap "
            "kesim tarihinden 10 gün sonradır; bu gün resmi tatile denk gelirse izleyen ilk iş günüdür.",
            "Asgari ödeme tutarı, kart limiti 50.000 TL'nin altında olan kartlarda dönem borcunun %20'si, kart limiti "
            "50.000 TL ve üzerinde olan kartlarda dönem borcunun %40'ıdır.",
            "Bir takvim yılı içinde üç kez üst üste asgari ödeme tutarını ödemeyen Kart Hamilinin kartı, asgari "
            "tutar ödenene kadar nakit kullanıma; borcun tamamı ödenene kadar ise limit artışına kapatılır.",
        ]),
        ("7. Taksitli İşlemler", [
            "Yurt içi alışverişlerde taksit sayısı, ilgili mevzuatta sektör bazında belirlenen üst sınırları aşamaz. "
            "Erguvan Bank kartlarında genel üst sınır 12 taksittir; cep telefonu ve bilgisayar alımlarında taksit "
            "sayısı 3 ile sınırlıdır.",
            "Kuyumculuk ürünleri, yemek, akaryakıt, telekomünikasyon ve hediye kartı alımlarında taksit uygulanmaz.",
        ]),
        ("8. Kartın Kaybolması veya Çalınması", [
            "Kartın kaybolması, çalınması veya izinsiz kullanıldığından şüphelenilmesi halinde Kart Hamili, durumu "
            "derhal 0850 000 00 00 numaralı Müşteri İletişim Merkezi'ne veya mobil uygulamaya bildirmelidir. "
            "Bildirim 7 gün 24 saat yapılabilir ve kart anında kullanıma kapatılır.",
            "Bildirimden önceki 24 saat içinde gerçekleşen hukuka aykırı kullanımlardan Kart Hamilinin sorumluluğu "
            "150 TL ile sınırlıdır. Kart Hamilinin ağır ihmali veya kastı bulunması halinde bu sınır uygulanmaz.",
            "Kayıp veya çalıntı nedeniyle yeniden basılan kart için kart yenileme ücreti alınır; tutar Ücret "
            "Tarifesi'nde yer alır.",
        ]),
        ("9. Cayma Hakkı ve Sözleşmenin Sona Ermesi", [
            "Kart Hamili, sözleşmenin kurulmasından itibaren 14 gün içinde herhangi bir gerekçe göstermeden cayma "
            "hakkını kullanabilir. Bu süre içinde kart kullanılmamışsa hiçbir ücret talep edilmez.",
            "Kart Hamili sözleşmeyi dilediği zaman, tüm borcunu ödemek kaydıyla, mobil uygulama, Müşteri İletişim "
            "Merkezi veya şubeler aracılığıyla feshedebilir. Banka ise fesih iradesini 30 gün önceden yazılı olarak "
            "bildirir.",
        ]),
        ("10. Bildirimler ve Uyuşmazlıklar", [
            "Sözleşme kapsamındaki değişiklikler Kart Hamiline en az 30 gün önceden yazılı olarak veya kalıcı veri "
            "saklayıcısı ile bildirilir. Kart Hamili değişikliği kabul etmezse, sözleşmeyi ücretsiz feshedebilir.",
            "Uyuşmazlıklarda Kart Hamili, parasal sınırlar dahilinde Tüketici Hakem Heyetlerine veya Tüketici "
            "Mahkemelerine başvurabilir. Şikâyet süreci için Bankanın Şikâyet ve İtiraz Prosedürü belgesine bakınız.",
        ]),
    ],
}

KVKK_NOTICE = {
    "file": "kvkk-aydinlatma-metni.pdf",
    "title": "Erguvan Bank Kişisel Verilerin Korunması Aydınlatma Metni",
    "subtitle": "6698 sayılı Kişisel Verilerin Korunması Kanunu kapsamında",
    "banner": BANNER_TR,
    "lang": "tr",
    "sections": [
        ("1. Veri Sorumlusu", [
            "6698 sayılı Kişisel Verilerin Korunması Kanunu (\"KVKK\") uyarınca kişisel verileriniz, veri sorumlusu "
            "sıfatıyla Erguvan Bank A.Ş. tarafından aşağıda açıklanan kapsamda işlenmektedir.",
            "Veri sorumlusu adresi: Genel Müdürlük, Banka Caddesi No:1, 34000 İstanbul (kurgusal adres).",
        ]),
        ("2. İşlenen Kişisel Veri Kategorileri", [
            "Kimlik verileri: ad, soyad, T.C. kimlik numarası, doğum tarihi, kimlik belgesi bilgileri.",
            "İletişim verileri: adres, cep telefonu numarası, e-posta adresi.",
            "Finansal veriler: hesap ve kart bilgileri, IBAN, gelir bilgisi, kredi notu ve KKB kayıtları.",
            "Müşteri işlem verileri: talep ve şikâyet kayıtları, işlem geçmişi.",
            "Görsel ve işitsel veriler: şubelerdeki güvenlik kamerası kayıtları ve Müşteri İletişim Merkezi "
            "görüşme ses kayıtları.",
            "Biyometrik veriler: yalnızca açık rızanız bulunması halinde mobil uygulamada yüz veya parmak izi ile "
            "giriş için kullanılan şablon veriler. Biyometrik veriler cihazınızda tutulur, Bankaya aktarılmaz.",
        ]),
        ("3. Kişisel Verilerin İşlenme Amaçları", [
            "Kişisel verileriniz; bankacılık ürün ve hizmetlerinin sunulması, kimlik doğrulama, kredi değerlendirmesi, "
            "dolandırıcılığın önlenmesi, yasal bildirim ve raporlama yükümlülüklerinin yerine getirilmesi, "
            "şikâyetlerin yönetimi ve hizmet kalitesinin ölçülmesi amaçlarıyla işlenir.",
            "Pazarlama amaçlı ileti gönderimi yalnızca açık rızanız ve ticari elektronik ileti onayınız varsa "
            "yapılır. Onayınızı mobil uygulamadaki Ayarlar > İletişim Tercihleri menüsünden dilediğiniz zaman geri "
            "alabilirsiniz.",
        ]),
        ("4. Hukuki Sebepler", [
            "Kişisel verileriniz KVKK'nın 5. maddesinde sayılan; kanunlarda açıkça öngörülmesi, sözleşmenin kurulması "
            "veya ifası, hukuki yükümlülüğün yerine getirilmesi ve meşru menfaat hukuki sebeplerine dayanılarak "
            "işlenir. Bu sebeplerin bulunmadığı hallerde açık rızanız alınır.",
        ]),
        ("5. Kişisel Verilerin Aktarılması", [
            "Kişisel verileriniz, yasal yükümlülükler kapsamında Bankacılık Düzenleme ve Denetleme Kurumu (BDDK), "
            "Mali Suçları Araştırma Kurulu (MASAK), Türkiye Cumhuriyet Merkez Bankası, Kredi Kayıt Bürosu ve "
            "yetkili kamu kurumları ile paylaşılabilir.",
            "Kart işlemlerinin gerçekleştirilmesi için kart kuruluşlarına ve hizmet aldığımız destek hizmeti "
            "kuruluşlarına, gizlilik sözleşmeleri çerçevesinde ve yalnızca gerekli ölçüde aktarım yapılır.",
            "Yurt dışına aktarım, yalnızca KVKK'nın 9. maddesindeki şartların sağlanması halinde yapılır. Örneğin "
            "SWIFT ile yurt dışına para transferi talimatınızda, alıcı bankaya iletilmesi gereken bilgiler aktarılır.",
        ]),
        ("6. Saklama Süreleri", [
            "Bankacılık işlemlerine ilişkin kayıtlar, ilgili mevzuat gereği işlem tarihinden itibaren 10 yıl süreyle "
            "saklanır.",
            "Müşteri İletişim Merkezi ses kayıtları 2 yıl, şube güvenlik kamerası kayıtları 6 ay süreyle saklanır. "
            "Reddedilen kredi başvurularına ait belgeler başvuru tarihinden itibaren 1 yıl saklanır.",
            "Saklama süresi sona eren kişisel veriler, periyodik imha sürecinde (6 ayda bir) silinir, yok edilir "
            "veya anonim hale getirilir.",
        ]),
        ("7. İlgili Kişinin Hakları", [
            "KVKK'nın 11. maddesi uyarınca; kişisel verilerinizin işlenip işlenmediğini öğrenme, işlenmişse buna "
            "ilişkin bilgi talep etme, işlenme amacını ve amacına uygun kullanılıp kullanılmadığını öğrenme, yurt "
            "içinde veya yurt dışında aktarıldığı üçüncü kişileri bilme haklarına sahipsiniz.",
            "Ayrıca eksik veya yanlış işlenmiş verilerin düzeltilmesini, KVKK'nın 7. maddesindeki şartlar "
            "çerçevesinde silinmesini veya yok edilmesini, bu işlemlerin aktarıldığı üçüncü kişilere bildirilmesini, "
            "otomatik sistemlerle analiz sonucu aleyhinize bir sonuç çıkmasına itiraz etmeyi ve kanuna aykırı işleme "
            "nedeniyle zarara uğramanız halinde zararın giderilmesini talep edebilirsiniz.",
        ]),
        ("8. Başvuru Yöntemi", [
            "Haklarınıza ilişkin taleplerinizi; yukarıdaki adrese ıslak imzalı dilekçe ile, kvkk@erguvanbank.example "
            "adresine güvenli elektronik imzalı e-posta ile veya mobil uygulamadaki KVKK Başvuru formu ile "
            "iletebilirsiniz.",
            "Başvurunuz, talebin niteliğine göre en kısa sürede ve en geç 30 gün içinde ücretsiz olarak sonuçlandırılır. "
            "İşlemin ayrıca bir maliyet gerektirmesi halinde Kişisel Verileri Koruma Kurulu tarafından belirlenen "
            "tarifedeki ücret alınabilir.",
            "Başvurunuzun reddedilmesi, cevabın yetersiz bulunması veya süresinde cevap verilmemesi halinde, cevabı "
            "öğrendiğiniz tarihten itibaren 30 gün ve her halde başvuru tarihinden itibaren 60 gün içinde Kişisel "
            "Verileri Koruma Kurulu'na şikâyette bulunabilirsiniz.",
        ]),
    ],
}

COMPLAINTS = {
    "file": "complaints-and-disputes-en.pdf",
    "title": "Erguvan Bank Complaints and Card Dispute Procedure",
    "subtitle": "Customer guide, version 2026.1",
    "banner": BANNER_EN,
    "lang": "en",
    "sections": [
        ("1. Purpose and Scope", [
            "This procedure explains how customers of Erguvan Bank can submit a complaint, how long each step takes, and "
            "how to dispute a card transaction they do not recognize or did not receive goods or services for.",
            "It applies to all retail customers, including holders of debit cards, credit cards and prepaid cards "
            "issued by Erguvan Bank.",
        ]),
        ("2. How to Submit a Complaint", [
            "You can submit a complaint through any of these channels: any Erguvan Bank branch, the Customer Contact "
            "Center on 0850 000 00 00, the Complaints form in the mobile app, or the contact form on the website.",
            "Please include your name, a way to reach you, the product concerned, and a short description of what "
            "happened. Do not send your full card number, PIN or mobile banking password in any message. Our staff "
            "will never ask for your PIN or password.",
        ]),
        ("3. Response Times", [
            "We acknowledge every complaint within 1 business day and give you a reference number.",
            "We aim to send a final written response within 20 business days. If the case needs information from a "
            "third party, such as a card network or a merchant, we will tell you the reason and the expected date "
            "before the 20 days run out.",
            "Complaints about a suspected fraud case are handled with priority and the related card or channel is "
            "blocked immediately while the review continues.",
        ]),
        ("4. Disputing a Card Transaction", [
            "If you see a transaction you did not make, or you paid for goods or services that were not delivered, "
            "you can open a dispute (chargeback request). Disputes must be raised within 90 days of the transaction "
            "date. After 90 days the card network rules may no longer allow a chargeback.",
            "To open a dispute, use Cards > Transaction Details > Dispute in the mobile app, or call the Customer "
            "Contact Center. You will be asked for the transaction date, amount, merchant name and, where relevant, "
            "proof that you tried to resolve the issue with the merchant first.",
            "For disputes of 5,000 TL or less, we may give a provisional credit to your account within 10 business "
            "days while the investigation continues. If the dispute is later decided in the merchant's favor, the "
            "provisional credit is reversed and we will explain why.",
            "Most investigations are completed within 45 days. Cases that go to card network arbitration can take up "
            "to 120 days.",
        ]),
        ("5. Unauthorized Transactions and Fraud", [
            "If you think your card details have been stolen, block the card at once from the mobile app (Cards > "
            "Temporarily Block) or by calling 0850 000 00 00, which is open 24 hours a day.",
            "Your liability for unauthorized use in the 24 hours before you report a lost or stolen credit card is "
            "limited to 150 TL, unless you acted with gross negligence or intent. After you report it, you are not "
            "liable for further unauthorized use.",
            "We will never call or message you to ask you to move money to a \"safe account\". If anyone asks you to "
            "do this, end the call and contact us through the official numbers.",
        ]),
        ("6. Escalation", [
            "If you are not satisfied with our final response, you can apply to the Consumer Arbitration Committees "
            "(Tüketici Hakem Heyeti) or Consumer Courts within the monetary limits set each year, or to the Customer "
            "Complaints Arbitration Committee of the Banks Association of Türkiye.",
            "Complaints about the processing of personal data can also be made to the Personal Data Protection "
            "Authority after you have first applied to the bank, as explained in the KVKK privacy notice.",
        ]),
    ],
}

DEPOSITS = {
    "file": "deposit-accounts-en.pdf",
    "title": "Erguvan Bank Deposit Accounts: Key Terms",
    "subtitle": "Demand, time deposit and foreign currency accounts",
    "banner": BANNER_EN,
    "lang": "en",
    "sections": [
        ("1. Account Types", [
            "Erguvan Bank offers demand (current) accounts in Turkish lira, US dollars, euros and pounds sterling, time "
            "deposit accounts in the same currencies, and a gold account held in grams.",
            "Anyone aged 18 or over with a valid identity document can open a demand account in the mobile app in a "
            "few minutes using video identification. Customers aged 15 to 18 can open a youth account with the "
            "consent of a parent or guardian at a branch.",
            "There is no account maintenance fee on demand accounts.",
        ]),
        ("2. Time Deposits", [
            "The minimum amount for a Turkish lira time deposit is 10,000 TL. For US dollar and euro time deposits "
            "the minimum is 1,000 units of the currency.",
            "Available terms are 32, 46, 92, 181 and 365 days. The indicative gross annual interest rates for Turkish "
            "lira time deposits opened through the mobile app are: 32 days 38.50%, 46 days 39.00%, 92 days 37.75%, "
            "181 days 35.00% and 365 days 31.50%. Branch rates may be up to 1 percentage point lower.",
            "Interest is calculated on an actual/365 basis and paid at maturity. At maturity the deposit renews "
            "automatically for the same term at the rate valid on the renewal date, unless you choose otherwise.",
        ]),
        ("3. Early Withdrawal", [
            "You can close a time deposit before maturity at any time. If you do, no interest is paid for the "
            "period that has passed, and only the principal is returned.",
            "Partial withdrawals from a time deposit are not allowed; to access part of the money you must close the "
            "deposit and open a new one.",
        ]),
        ("4. Withholding Tax", [
            "Interest earned on deposits is subject to withholding tax (stopaj), which the bank deducts at maturity "
            "and pays to the tax office on your behalf.",
            "In this sample document the withholding tax rate for Turkish lira deposits is 15% for terms up to 6 "
            "months, 12% for terms up to 1 year and 10% for terms longer than 1 year. Rates are set by Presidential "
            "Decree and may change.",
        ]),
        ("5. Deposit Insurance", [
            "Savings deposits of real persons are insured by the Savings Deposit Insurance Fund (TMSF). In this sample "
            "document the insured amount is 950,000 TL per person per bank, covering principal and interest together.",
            "Deposits of commercial customers, deposits of bank board members and deposits linked to criminal "
            "proceedings are not covered.",
        ]),
        ("6. Dormant Accounts", [
            "An account becomes dormant if there is no transaction or written instruction from the customer for 10 "
            "years. We will try to contact you before this happens.",
            "Balances in accounts that remain dormant are transferred to the Savings Deposit Insurance Fund as "
            "required by the Banking Law. You can still claim the money from the Fund later.",
        ]),
    ],
}

PDF_DOCS = [CARD_AGREEMENT, KVKK_NOTICE, COMPLAINTS, DEPOSITS]


def find_font() -> tuple[str, str]:
    candidates = [
        ("C:/Windows/Fonts/DejaVuSans.ttf", "C:/Windows/Fonts/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ]
    for regular, bold in candidates:
        if Path(regular).exists() and Path(bold).exists():
            return regular, bold
    sys.exit("No TrueType font with Turkish characters found (looked for DejaVu Sans and Arial).")


def build_pdf(doc: dict) -> None:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    regular, bold = find_font()
    pdfmetrics.registerFont(TTFont("Body", regular))
    pdfmetrics.registerFont(TTFont("Body-Bold", bold))

    navy = HexColor("#16324f")
    title = ParagraphStyle("t", fontName="Body-Bold", fontSize=17, leading=21, textColor=navy, spaceAfter=4)
    subtitle = ParagraphStyle("s", fontName="Body", fontSize=10.5, leading=14, textColor=HexColor("#555555"))
    banner = ParagraphStyle("b", fontName="Body", fontSize=8.5, leading=11, textColor=HexColor("#9a3412"),
                            backColor=HexColor("#fff7ed"), borderPadding=6, spaceBefore=10, spaceAfter=14)
    heading = ParagraphStyle("h", fontName="Body-Bold", fontSize=12, leading=16, textColor=navy,
                             spaceBefore=12, spaceAfter=5)
    body = ParagraphStyle("p", fontName="Body", fontSize=10.5, leading=15.5, spaceAfter=7)

    page_word = "Sayfa" if doc["lang"] == "tr" else "Page"

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Body", 8)
        canvas.setFillColor(HexColor("#777777"))
        canvas.drawString(2 * cm, 1.2 * cm, f"Erguvan Bank A.Ş. | {doc['title']}")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"{page_word} {d.page}")
        canvas.restoreState()

    story = [Paragraph(doc["title"], title), Paragraph(doc["subtitle"], subtitle), Paragraph(doc["banner"], banner)]
    for head, paragraphs in doc["sections"]:
        story.append(Paragraph(head, heading))
        for p in paragraphs:
            story.append(Paragraph(p, body))
        story.append(Spacer(1, 2))

    pdf = SimpleDocTemplate(str(OUT / doc["file"]), pagesize=A4, leftMargin=2.2 * cm, rightMargin=2.2 * cm,
                            topMargin=2 * cm, bottomMargin=2.2 * cm, title=doc["title"], author="Erguvan Bank (synthetic)")
    pdf.build(story, onFirstPage=footer, onLaterPages=footer)


# ---------------------------------------------------------------------------
# Word documents
# ---------------------------------------------------------------------------


def loan_example_rows() -> list[list[str]]:
    rows = []
    for amount, months in [(50_000, 12), (100_000, 12), (100_000, 24), (250_000, 36)]:
        rate = next(r for lo, hi, r in PERSONAL_RATES if lo <= months <= hi) / 100
        eff = rate * (1 + BSMV_LOAN + KKDF_LOAN)
        pay = annuity(amount, eff, months)
        rows.append([f"{tr_money(amount)} TL", f"{months} ay", f"%{rate * 100:.2f}".replace(".", ","),
                     f"{tr_money(pay)} TL", f"{tr_money(pay * months)} TL"])
    return rows


PERSONAL_LOAN = {
    "file": "ihtiyac-kredisi-urun-rehberi.docx",
    "title": "Erguvan Bank İhtiyaç Kredisi Ürün Rehberi",
    "banner": BANNER_TR,
    "blocks": [
        ("h1", "1. Ürün Özeti"),
        ("p", "İhtiyaç kredisi; eğitim, sağlık, tatil veya ev eşyası gibi kişisel ihtiyaçları finanse etmek için "
              "kullandırılan, eşit taksitli ve sabit faizli tüketici kredisidir."),
        ("p", "Kredi tutarı 10.000 TL ile 500.000 TL arasındadır. Vade 3 ile 36 ay arasında seçilebilir. Krediler "
              "yalnızca Türk lirası cinsinden kullandırılır."),
        ("h1", "2. Başvuru Koşulları"),
        ("p", "Başvuru sahibinin 18 yaşını doldurmuş ve kredi vadesinin sonunda 70 yaşını aşmamış olması, Türkiye'de "
              "yerleşik olması ve en az 6 aydır düzenli gelir elde ediyor olması gerekir."),
        ("p", "Kredi değerlendirmesinde Kredi Kayıt Bürosu (KKB) kredi notu, mevcut borç yükü ve gelir bilgisi birlikte "
              "dikkate alınır. Aylık toplam kredi taksitlerinin aylık net gelirin %50'sini aşmaması beklenir."),
        ("h1", "3. Gerekli Belgeler"),
        ("p", "Mobil uygulamadan yapılan başvurularda belge gerekmez; gelir ve adres bilgisi e-Devlet entegrasyonu ile "
              "müşterinin onayıyla alınır. Şube başvurularında geçerli kimlik belgesi ve son 3 aya ait gelir belgesi "
              "(maaş bordrosu veya SGK hizmet dökümü) istenir."),
        ("h1", "4. Faiz, Vergi ve Masraflar"),
        ("p", "Faiz oranı kredi vadesine göre belirlenir ve kredi süresince sabittir. Güncel aylık faiz oranları Ücret "
              "Tarifesi'nin Faiz Oranları sayfasında yer alır."),
        ("p", "İhtiyaç kredilerinde faiz tutarı üzerinden %15 BSMV (Banka ve Sigorta Muameleleri Vergisi) ve %15 KKDF "
              "(Kaynak Kullanımını Destekleme Fonu) tahsil edilir. Bu vergiler taksitlere dahil edilir."),
        ("p", "Kredi tahsis ücreti, kredi tutarının binde 5'idir (%0,5). Bunun dışında dosya masrafı alınmaz. Hayat "
              "sigortası isteğe bağlıdır; kredi kullandırımı sigorta şartına bağlanamaz."),
        ("h2", "4.1 Örnek Ödeme Tablosu"),
        ("p", "Aşağıdaki tablo; vadeye göre faiz oranı, %15 BSMV ve %15 KKDF dahil eşit taksit tutarlarını gösterir. "
              "Kredi tahsis ücreti tabloya dahil değildir."),
        ("table", [["Kredi Tutarı", "Vade", "Aylık Faiz", "Aylık Taksit", "Toplam Geri Ödeme"]] + loan_example_rows()),
        ("h1", "5. Erken Kapama ve Ara Ödeme"),
        ("p", "Kredi borcunun tamamı veya bir kısmı vade sonundan önce ödenebilir. Erken ödemede, ödenen tutara düşen "
              "faiz ve vergiler indirilir."),
        ("p", "Erken ödeme ücreti, kalan vadesi 36 ay ve altında olan kredilerde erken ödenen anapara tutarının %1'i, "
              "kalan vadesi 36 aydan uzun olan kredilerde %2'sidir."),
        ("h1", "6. Gecikme ve Takip"),
        ("p", "Taksitin vadesinde ödenmemesi halinde, gecikilen tutara akdi faiz oranının %30 fazlasını aşmayacak "
              "şekilde gecikme faizi uygulanır. Gecikme 30 günü aştığında KKB kaydına yansır."),
        ("p", "Ödenmeyen taksit sayısı ardışık iki taksite ulaşırsa Banka, 30 gün süre vererek borcun tamamını "
              "muaccel hale getirebilir. Gecikmenin 90 günü aşması halinde yasal takip başlatılabilir."),
        ("h1", "7. Cayma Hakkı"),
        ("p", "Tüketici, kredi sözleşmesinin kurulduğu tarihten itibaren 14 gün içinde gerekçe göstermeden cayma "
              "hakkını kullanabilir. Bu durumda anapara ile kullanım süresine ait faiz 30 gün içinde iade edilir; "
              "kredi tahsis ücreti iade edilir."),
    ],
}

MORTGAGE = {
    "file": "housing-loan-guide-en.docx",
    "title": "Erguvan Bank Housing Loan Guide",
    "banner": BANNER_EN,
    "blocks": [
        ("h1", "1. Overview"),
        ("p", "An Erguvan Bank housing loan finances the purchase of a completed residential property in Türkiye. The "
              "loan is secured by a first-degree mortgage on the property and repaid in equal monthly instalments at "
              "a fixed rate."),
        ("p", "Loan amounts start at 250,000 TL. Terms range from 12 to 120 months. Current monthly rates are listed "
              "on the Interest Rates sheet of the fee schedule."),
        ("h1", "2. Loan-to-Value Limits"),
        ("p", "For a buyer's first home, the loan can cover up to 80% of the lower of the appraised value and the "
              "sale price. For a second or further home, the limit is 60%."),
        ("p", "The appraisal is carried out by a licensed valuation firm chosen by the bank. The appraisal fee is "
              "charged to the customer even if the loan is not approved; the amount is in the fee schedule."),
        ("h1", "3. Eligibility"),
        ("p", "Applicants must be at least 18 years old and no older than 75 at the end of the loan term. Foreign "
              "nationals with a valid Turkish residence permit and income that can be documented in Türkiye may also "
              "apply."),
        ("p", "Up to two co-borrowers, such as a spouse, can be added to the application so that their income is "
              "counted."),
        ("h1", "4. Taxes and Insurance"),
        ("p", "Housing loans for individuals are exempt from BSMV and KKDF, so no tax is added to the interest."),
        ("p", "Compulsory earthquake insurance (DASK) and fire insurance on the property are required for the whole "
              "loan term, with the bank named as the beneficiary. You may buy these policies from any insurer. Life "
              "insurance is optional."),
        ("h1", "5. Fees"),
        ("p", "Housing loans carry an allocation fee of 0.5% of the loan amount, the appraisal fee and the mortgage "
              "registration fee. All amounts are listed in the fee schedule. Land registry charges are paid to the "
              "Land Registry Office, not to the bank."),
        ("h1", "6. Early Repayment"),
        ("p", "You may repay all or part of the loan early. For fixed-rate housing loans the early repayment fee is "
              "2% of the principal repaid early. There is no fee for repayments made because the property was "
              "damaged in an earthquake and the DASK payment is used."),
        ("h1", "7. Application Steps"),
        ("p", "1) Pre-approval in the mobile app, usually within one business day. 2) Choose the property and book the "
              "appraisal. 3) Sign the loan agreement at a branch. 4) Mortgage registration and payment to the seller "
              "on the same day at the Land Registry Office."),
    ],
}

FAQ = {
    "file": "dijital-bankacilik-sss.docx",
    "title": "Erguvan Bank Dijital Bankacılık Sıkça Sorulan Sorular",
    "banner": BANNER_TR,
    "blocks": [
        ("h1", "Giriş ve Güvenlik"),
        ("h2", "Mobil bankacılık şifremi unuttum, ne yapmalıyım?"),
        ("p", "Giriş ekranındaki \"Şifremi Unuttum\" adımını seçin. T.C. kimlik numaranızı, banka veya kredi kartınızın "
              "şifresini ve cep telefonunuza gelen tek kullanımlık kodu girerek yeni şifre oluşturabilirsiniz. Kartınız "
              "yoksa görüntülü görüşme ile kimlik doğrulaması yapılır."),
        ("h2", "Oturumum neden kapanıyor?"),
        ("p", "Güvenliğiniz için mobil uygulamada 5 dakika, internet şubesinde 10 dakika boyunca işlem yapılmazsa "
              "oturum otomatik olarak sonlandırılır."),
        ("h2", "Yeni bir telefona geçtim, uygulamayı nasıl kullanırım?"),
        ("p", "Uygulamayı yeni cihazınıza yükleyip giriş yaptığınızda cihaz tanımlama adımı başlar. SMS ile gelen kod ve "
              "yüz doğrulaması tamamlandıktan sonra yeni cihaz tanımlanır; eski cihazdaki oturumlar kapatılır. Yeni "
              "cihazda ilk 24 saat boyunca başkasına para transferi limiti 10.000 TL ile sınırlıdır."),
        ("h2", "Banka benden şifremi ister mi?"),
        ("p", "Hayır. Erguvan Bank çalışanları telefon, SMS veya e-posta ile hiçbir zaman şifrenizi, kart şifrenizi veya "
              "tek kullanımlık kodunuzu istemez."),
        ("h1", "Para Transferleri"),
        ("h2", "Havale, EFT ve FAST arasındaki fark nedir?"),
        ("p", "Havale, Erguvan Bank hesapları arasındaki transferdir ve 7 gün 24 saat anında gerçekleşir. EFT, başka "
              "bankalara yapılan transferdir ve hafta içi 09:00-17:00 saatleri arasında işlenir; bu saatler dışındaki "
              "EFT talimatları ilk iş günü işleme alınır. FAST ise başka bankalara 7 gün 24 saat anında transfer "
              "sağlar; tek işlemde en fazla 100.000 TL gönderilebilir."),
        ("h2", "Günlük transfer limitim nedir?"),
        ("p", "Mobil bankacılıkta başkasına yapılan havale, EFT ve FAST işlemleri için varsayılan günlük toplam limit "
              "50.000 TL'dir. Limitinizi uygulamadaki Ayarlar > Limitler menüsünden 250.000 TL'ye kadar "
              "artırabilirsiniz. Daha yüksek limitler için şubeye başvurmanız gerekir."),
        ("h2", "Yurt dışına para gönderebilir miyim?"),
        ("p", "Evet. Mobil uygulamada SWIFT ile ABD doları ve euro cinsinden yurt dışına transfer yapabilirsiniz. Saat "
              "16:00'ya kadar verilen talimatlar aynı gün işleme alınır. Ücretler Ücret Tarifesi'nde yer alır."),
        ("h2", "Yanlış hesaba para gönderdim, ne yapmalıyım?"),
        ("p", "Erguvan Bank, alıcının onayı olmadan parayı geri alamaz. Müşteri İletişim Merkezi'ni arayarak iade talebi "
              "oluşturabilirsiniz; talebiniz alıcı bankaya iletilir ve alıcıdan iade izni istenir."),
        ("h1", "Kartlar ve Hesaplar"),
        ("h2", "Kartımı geçici olarak nasıl kapatabilirim?"),
        ("p", "Mobil uygulamada Kartlarım > Kart Ayarları > Geçici Kapat adımını kullanın. Kartınızı aynı menüden "
              "istediğiniz zaman yeniden açabilirsiniz. Kart kayıp veya çalıntı ise kalıcı olarak kapatıp yeni kart "
              "talep edin."),
        ("h2", "İnternet alışverişlerini kapatabilir miyim?"),
        ("p", "Evet. Kartlarım > Kart Ayarları > İnternet ve Yurt Dışı Kullanım menüsünden internet alışverişini ve yurt "
              "dışı kullanımını ayrı ayrı açıp kapatabilirsiniz."),
        ("h2", "Hesabımı mobil uygulamadan kapatabilir miyim?"),
        ("p", "Bakiyesi sıfır olan ve bağlı talimatı bulunmayan vadesiz hesaplarınızı mobil uygulamadan kapatabilirsiniz. "
              "Vadeli hesaplar ve kredi bağlantılı hesaplar yalnızca şubeden kapatılabilir."),
        ("h2", "Hesap özetimi nasıl alırım?"),
        ("p", "Kredi kartı ekstreniz ve hesap özetleriniz e-posta ile ücretsiz gönderilir ve mobil uygulamada son 24 "
              "aya kadar görüntülenebilir. Posta ile basılı ekstre gönderimi ücrete tabidir."),
    ],
}

WORD_DOCS = [PERSONAL_LOAN, MORTGAGE, FAQ]


def build_docx(doc: dict) -> None:
    from docx import Document
    from docx.shared import Pt, RGBColor

    d = Document()
    d.core_properties.title = doc["title"]
    d.core_properties.author = "Erguvan Bank (synthetic)"
    d.add_heading(doc["title"], level=0)
    note = d.add_paragraph()
    run = note.add_run(doc["banner"])
    run.italic = True
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x9A, 0x34, 0x12)
    for kind, content in doc["blocks"]:
        if kind == "h1":
            d.add_heading(content, level=1)
        elif kind == "h2":
            d.add_heading(content, level=2)
        elif kind == "p":
            d.add_paragraph(content)
        elif kind == "table":
            table = d.add_table(rows=len(content), cols=len(content[0]))
            table.style = "Light Grid Accent 1"
            for i, row in enumerate(content):
                for j, value in enumerate(row):
                    table.cell(i, j).text = value
    d.save(OUT / doc["file"])


# ---------------------------------------------------------------------------
# Excel workbooks
# ---------------------------------------------------------------------------

FEE_SHEETS = {
    "Hesap Ücretleri": [
        ["Kod", "Hizmet", "Kanal", "Ücret", "Açıklama"],
        ["H-01", "Vadesiz hesap işletim ücreti", "Tümü", "0,00 TL", "Bireysel vadesiz hesaplardan işletim ücreti alınmaz."],
        ["H-02", "Hesap özeti (e-posta)", "Dijital", "0,00 TL", ""],
        ["H-03", "Hesap özeti (posta ile basılı)", "Posta", "15,00 TL", "Her gönderim için."],
        ["H-04", "Hesap hareket dökümü (şubeden basılı)", "Şube", "25,00 TL", "Son 12 ay ücretsiz e-posta ile alınabilir."],
        ["H-05", "Erguvan Bank ATM'sinden para çekme", "ATM", "0,00 TL", ""],
        ["H-06", "Başka banka ATM'sinden para çekme", "ATM", "12,50 TL", "Banka kartı ile her işlem için."],
        ["H-07", "Yurt dışı ATM'den para çekme", "ATM", "%2 (en az 3 USD)", "İşlem tutarı üzerinden."],
        ["H-08", "Kiralık kasa (küçük boy, yıllık)", "Şube", "2.400,00 TL", "Kasa hizmeti veren şubelerde."],
        ["H-09", "Kiralık kasa (büyük boy, yıllık)", "Şube", "4.800,00 TL", "Kasa hizmeti veren şubelerde."],
    ],
    "Kart Ücretleri": [
        ["Kod", "Hizmet", "Kart Tipi", "Ücret", "Açıklama"],
        ["K-01", "Yıllık kart ücreti", "Classic", f"{tr_money(CARD_FEES['Classic'])} TL", "%5 BSMV dahildir."],
        ["K-02", "Yıllık kart ücreti", "Gold", f"{tr_money(CARD_FEES['Gold'])} TL", "%5 BSMV dahildir."],
        ["K-03", "Yıllık kart ücreti", "Platinum", f"{tr_money(CARD_FEES['Platinum'])} TL", "%5 BSMV dahildir."],
        ["K-04", "Yıllık kart ücreti", "Ücretsiz Temel Kart", "0,00 TL", "Temel özellikli, ödül puanı yoktur."],
        ["K-05", "Ek kart yıllık ücreti", "Classic", "0,00 TL", ""],
        ["K-06", "Ek kart yıllık ücreti", "Gold / Platinum", "350,00 TL", ""],
        ["K-07", "Kart yenileme (kayıp/çalıntı)", "Tümü", "120,00 TL", "Süresi dolan kartların yenilenmesi ücretsizdir."],
        ["K-08", "Nakit avans ücreti", "Kredi kartı", "%1 (en az 25,00 TL)", "İşlem tutarı üzerinden."],
        ["K-09", "Banka kartı yıllık ücreti", "Banka kartı", "0,00 TL", ""],
    ],
    "Transfer Ücretleri": [
        ["Kod", "İşlem", "Kanal", "Tutar Aralığı", "Ücret", "Açıklama"],
        ["T-01", "Havale (Erguvan Bank içi)", "Tümü", "Tüm tutarlar", "0,00 TL", ""],
        ["T-02", "EFT", "Mobil / İnternet", "0 - 10.000 TL", "8,50 TL", ""],
        ["T-03", "EFT", "Mobil / İnternet", "10.000 TL üzeri", "16,75 TL", ""],
        ["T-04", "FAST", "Mobil / İnternet", "0 - 100.000 TL", "6,00 TL", "FAST tek işlem üst limiti 100.000 TL'dir."],
        ["T-05", "EFT", "Şube", "Tüm tutarlar", "45,00 TL", ""],
        ["T-06", "SWIFT giden transfer (USD/EUR)", "Mobil / İnternet", "Tüm tutarlar", "%0,1 (en az 25, en çok 150 USD/EUR)", "Muhabir banka masrafları hariç."],
        ["T-07", "SWIFT giden transfer (USD/EUR)", "Şube", "Tüm tutarlar", "%0,2 (en az 40, en çok 250 USD/EUR)", "Muhabir banka masrafları hariç."],
        ["T-08", "SWIFT gelen transfer", "Tümü", "Tüm tutarlar", "10 USD/EUR", ""],
    ],
    "Kredi Ücretleri": [
        ["Kod", "Hizmet", "Ürün", "Ücret", "Açıklama"],
        ["L-01", "Kredi tahsis ücreti", "İhtiyaç / Taşıt / Konut", "Kredi tutarının %0,5'i", ""],
        ["L-02", "Ekspertiz (değerleme) ücreti", "Konut", "3.500,00 TL", "Kredi onaylanmasa da tahsil edilir."],
        ["L-03", "İpotek tesis ücreti", "Konut", "1.250,00 TL", "Tapu harçları hariç."],
        ["L-04", "Rehin tesis ücreti", "Taşıt", "750,00 TL", ""],
        ["L-05", "Erken ödeme ücreti", "İhtiyaç / Taşıt", "%1 veya %2", "Kalan vade 36 ay ve altı %1, üzeri %2."],
        ["L-06", "Erken ödeme ücreti", "Konut (sabit faizli)", "%2", "Erken ödenen anapara üzerinden."],
    ],
    "Vergiler": [
        ["Vergi", "Ürün", "Oran", "Matrah"],
        ["BSMV", "İhtiyaç kredisi", "%15", "Faiz tutarı"],
        ["KKDF", "İhtiyaç kredisi", "%15", "Faiz tutarı"],
        ["BSMV", "Taşıt kredisi", "%15", "Faiz tutarı"],
        ["KKDF", "Taşıt kredisi", "%15", "Faiz tutarı"],
        ["BSMV", "Konut kredisi", "%0", "Bireysel konut kredileri muaftır."],
        ["KKDF", "Konut kredisi", "%0", "Bireysel konut kredileri muaftır."],
        ["BSMV", "Ücret ve komisyonlar", "%5", "Tarifedeki ücretlere dahildir."],
    ],
    "Faiz Oranları": [
        ["Ürün", "Vade Alt (ay)", "Vade Üst (ay)", "Aylık Faiz (%)"],
        *[["İhtiyaç kredisi", lo, hi, r] for lo, hi, r in PERSONAL_RATES],
        *[["Taşıt kredisi", lo, hi, r] for lo, hi, r in VEHICLE_RATES],
        *[["Konut kredisi", lo, hi, r] for lo, hi, r in HOUSING_RATES],
        ["Kredili mevduat hesabı", 1, 1, 4.25],
    ],
}

BRANCHES = [
    ["Şube Kodu", "Şube Adı", "İl", "İlçe", "Adres", "Telefon", "Çalışma Saatleri", "Kiralık Kasa", "Döviz Gişesi", "Engelli Erişimi"],
    ["1001", "Kadıköy", "İstanbul", "Kadıköy", "Erguvan Bank Sok. No:12, Caferağa", "0216 000 10 01", "Hafta içi 09:00-17:00, Cumartesi 10:00-14:00", "Var", "Var", "Var"],
    ["1002", "Beşiktaş", "İstanbul", "Beşiktaş", "Erguvan Bank Cad. No:45, Sinanpaşa", "0212 000 10 02", "Hafta içi 09:00-17:00", "Var", "Var", "Var"],
    ["1003", "Şişli Merkez", "İstanbul", "Şişli", "Erguvan Bank Bulvarı No:7, Halaskargazi", "0212 000 10 03", "Hafta içi 09:00-17:00", "Yok", "Var", "Var"],
    ["1004", "Bakırköy", "İstanbul", "Bakırköy", "Erguvan Bank Sok. No:3, Zeytinlik", "0212 000 10 04", "Hafta içi 09:00-17:00", "Var", "Yok", "Var"],
    ["1005", "Ümraniye", "İstanbul", "Ümraniye", "Erguvan Bank Cad. No:88, Atakent", "0216 000 10 05", "Hafta içi 09:30-17:30", "Yok", "Yok", "Yok"],
    ["2001", "Kızılay", "Ankara", "Çankaya", "Erguvan Bank Cad. No:21, Kızılay", "0312 000 20 01", "Hafta içi 09:00-17:00", "Var", "Var", "Var"],
    ["2002", "Bahçelievler", "Ankara", "Çankaya", "Erguvan Bank Sok. No:5, Bahçelievler", "0312 000 20 02", "Hafta içi 09:00-17:00", "Yok", "Yok", "Var"],
    ["3001", "Konak", "İzmir", "Konak", "Erguvan Bank Bulvarı No:14, Alsancak", "0232 000 30 01", "Hafta içi 09:00-17:00", "Var", "Var", "Var"],
    ["3002", "Bornova", "İzmir", "Bornova", "Erguvan Bank Cad. No:9, Kazımdirik", "0232 000 30 02", "Hafta içi 09:00-17:00, Cumartesi 10:00-14:00", "Yok", "Var", "Var"],
    ["3003", "Karşıyaka", "İzmir", "Karşıyaka", "Erguvan Bank Sok. No:31, Bostanlı", "0232 000 30 03", "Hafta içi 09:00-17:00", "Var", "Yok", "Yok"],
    ["4001", "Nilüfer", "Bursa", "Nilüfer", "Erguvan Bank Cad. No:2, Fethiye", "0224 000 40 01", "Hafta içi 09:00-17:00", "Var", "Var", "Var"],
    ["5001", "Muratpaşa", "Antalya", "Muratpaşa", "Erguvan Bank Bulvarı No:60, Lara", "0242 000 50 01", "Hafta içi 09:00-17:00, Cumartesi 10:00-14:00", "Yok", "Var", "Var"],
    ["6001", "Odunpazarı", "Eskişehir", "Odunpazarı", "Erguvan Bank Sok. No:17, Arifiye", "0222 000 60 01", "Hafta içi 09:00-17:00", "Yok", "Yok", "Var"],
    ["7001", "Ortahisar", "Trabzon", "Ortahisar", "Erguvan Bank Cad. No:4, Kemerkaya", "0462 000 70 01", "Hafta içi 09:00-17:00", "Var", "Yok", "Var"],
]


def build_xlsx(file: str, title: str, sheets: dict[str, list[list]], banner: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    head_fill = PatternFill("solid", fgColor="16324F")
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        ws.append([banner])
        ws["A1"].font = Font(italic=True, color="9A3412", size=9)
        for row in rows:
            ws.append(row)
        for cell in ws[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head_fill
            cell.alignment = Alignment(vertical="center")
        for col in ws.columns:
            letter = col[0].column_letter
            width = max(len(str(c.value)) for c in col[1:] if c.value is not None) if len(col) > 1 else 10
            ws.column_dimensions[letter].width = min(max(width + 2, 10), 60)
        ws.freeze_panes = "A3"
    wb.properties.title = title
    wb.properties.creator = "Erguvan Bank (synthetic)"
    wb.save(OUT / file)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for doc in PDF_DOCS:
        build_pdf(doc)
        print("wrote", doc["file"])
    for doc in WORD_DOCS:
        build_docx(doc)
        print("wrote", doc["file"])
    build_xlsx("ucret-tarifesi-2026.xlsx", "Erguvan Bank Ücret Tarifesi 2026", FEE_SHEETS, BANNER_TR)
    print("wrote ucret-tarifesi-2026.xlsx")
    build_xlsx("subeler.xlsx", "Erguvan Bank Şube Listesi", {"Şubeler": BRANCHES}, BANNER_TR)
    print("wrote subeler.xlsx")


if __name__ == "__main__":
    main()
