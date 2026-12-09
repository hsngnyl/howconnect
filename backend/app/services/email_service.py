from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import html
import smtplib
from typing import Any

from app.core.config import settings

REL_TR = {
    "FAMILY": "Aile Bağlantısı",
    "CLOSE_FRIEND": "Çok Yakın Arkadaş",
    "FRIEND": "Arkadaş",
    "COLLEAGUE": "İş Arkadaşı",
    "SCHOOLMATE": "Okul Arkadaşı",
    "ACQUAINTANCE": "Tanıdık",
    "FOLLOWER": "Takipçi",
}


def render_search_report_html(
    recipient_name: str,
    search_title: str,
    paths_data: list[dict[str, Any]],
) -> str:
    safe_name = html.escape(recipient_name)
    safe_title = html.escape(search_title)

    cards_html = []
    for idx, p in enumerate(paths_data):
        is_warmest = p.get("is_recommended_warmest", False)
        badge_bg = "#10b981" if is_warmest else "#334155"
        border_col = "#10b981" if is_warmest else "#e2e8f0"
        label = html.escape(p.get("label", f"Rota #{idx + 1}"))
        hop_count = p.get("hop_count", 0)
        avg_warmth = p.get("avg_warmth", 0)

        nodes = p.get("nodes", [])
        edges = p.get("edges", [])
        chain_parts = []
        for n_idx, node in enumerate(nodes):
            n_name = html.escape(node.get("full_name", ""))
            n_sub = html.escape(
                " • ".join(filter(None, [node.get("job_title"), node.get("company")]))
            )
            chain_parts.append(
                f'<span style="display:inline-block;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;padding:6px 10px;margin:3px 0;font-size:13px;color:#0f172a;">'
                f"<strong>{n_name}</strong>"
                + (f'<br/><span style="font-size:11px;color:#64748b;">{n_sub}</span>' if n_sub else "")
                + "</span>"
            )
            if n_idx < len(edges):
                e = edges[n_idx]
                rel_label = html.escape(REL_TR.get(e.get("relationship_type", ""), ""))
                w_score = e.get("warmth_score", 0)
                plats = ", ".join(e.get("platforms", []))
                chain_parts.append(
                    f'<span style="display:inline-block;padding:0 8px;font-size:11px;color:#059669;font-weight:600;">'
                    f"— [{rel_label} • Skor {w_score} • {html.escape(plats)}] →"
                    f"</span>"
                )

        cards_html.append(
            f"""
            <div style="border:2px solid {border_col};border-radius:12px;padding:16px;margin-bottom:16px;background:#ffffff;">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                <span style="background:{badge_bg};color:#ffffff;font-size:12px;font-weight:700;padding:4px 10px;border-radius:999px;">
                  {label}
                </span>
                <span style="font-size:12px;color:#475569;">
                  <strong>{hop_count} Adım</strong> &bull; Ortalama Sıcaklık: <strong>{avg_warmth}</strong>
                </span>
              </div>
              <div style="line-height:1.8;">
                {''.join(chain_parts)}
              </div>
            </div>
            """
        )

    if not cards_html:
        cards_html.append(
            '<p style="color:#64748b;font-size:14px;">Bu arama için uygun köprü yolu bulunamadı.</p>'
        )

    return f"""<!DOCTYPE html>
<html lang="tr">
<head><meta charset="utf-8" /></head>
<body style="margin:0;padding:24px;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  <div style="max-width:680px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 10px 25px rgba(15,23,42,0.08);">
    <div style="background:linear-gradient(135deg,#312e81,#0f766e);padding:28px 32px;color:#ffffff;">
      <div style="font-size:12px;letter-spacing:1.2px;text-transform:uppercase;opacity:0.85;">HowConnect Köprü Raporu</div>
      <h1 style="margin:6px 0 0 0;font-size:22px;font-weight:700;">{safe_title}</h1>
      <p style="margin:8px 0 0 0;font-size:13px;opacity:0.9;">Merhaba {safe_name}, talep ettiğiniz sosyal bağlantı ve köprü analizi aşağıdadır.</p>
    </div>
    <div style="padding:24px 32px;">
      {''.join(cards_html)}
      <div style="margin-top:20px;padding:14px;background:#f8fafc;border-radius:10px;border:1px solid #e2e8f0;font-size:12px;color:#475569;">
        <strong>Gizlilik Notu:</strong> Üye olmayan ara kişiler gizlilik politikamız gereği maskelenmiştir. Tanıştırma başlatmak için HowConnect panelinizden ilk aracıya onaylı köprü talebi gönderebilirsiniz.
      </div>
    </div>
    <div style="background:#0f172a;color:#94a3b8;padding:18px 32px;font-size:12px;text-align:center;">
      Bu rapor <strong style="color:#e2e8f0;">{html.escape(settings.MAIL_FROM)}</strong> tarafından otomatik oluşturulmuştur. &copy; HowConnect
    </div>
  </div>
</body>
</html>"""


def send_html_email(to_email: str, subject: str, html_body: str) -> dict[str, Any]:
    """
    SMTP_HOST tanımlıysa gerçek e-posta gönderir; yerel ortamda SMTP yoksa
    önizleme modunda HTML çıktısını döner.
    """
    if not settings.SMTP_HOST:
        return {
            "delivered": False,
            "delivery_mode": "local_preview",
            "mail_from": settings.MAIL_FROM,
            "recipient": to_email,
            "subject": subject,
            "message": f"Yerel mod: Rapor {settings.MAIL_FROM} şablonuyla oluşturuldu (Canlıda SMTP ayarlarıyla gerçek e-posta gönderilir).",
            "html_body": html_body,
        }

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{settings.MAIL_FROM_NAME} <{settings.MAIL_FROM}>"
    msg["To"] = to_email
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.sendmail(settings.MAIL_FROM, [to_email], msg.as_string())

    return {
        "delivered": True,
        "delivery_mode": "smtp",
        "mail_from": settings.MAIL_FROM,
        "recipient": to_email,
        "subject": subject,
        "message": f"Rapor {settings.MAIL_FROM} adresinden {to_email} adresine gönderildi.",
        "html_body": html_body,
    }
