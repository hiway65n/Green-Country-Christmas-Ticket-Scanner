"""Unit tests for the Bartlesville Radio Green Country Christmas HTML scraper."""

from app.scraper import parse_winning_numbers_html

SAMPLE_HTML = """
<!DOCTYPE html>
<html>
<body>
<div id="page-content">
  <p><strong><em><span style="text-decoration: underline;">Daily Prize Drawing Numbers for Monday, Dec. 7th:</span></em></strong></p>
  <p>0-32-80-46&nbsp; Rechargeable Guardian Flashlight from Action Communications</p>
  <p>0-64-20-01&nbsp; Family 4 Pack to Christmas in the Ville from Bartlesville Chamber of Commerce</p>
  <p>0-13-00-83&nbsp; $100 Gift Card from Hideaway Pizza</p>
  <p>Winners need to come to KWON-KYFM-KRIG-KPGM Studios and present the winning ticket to redeem their prize. New numbers will be selected for prizes not claimed within 3 business days or Wednesday, December 9<sup>th</sup> at 5pm.</p>

  <p><strong><em><span style="text-decoration: underline;">Daily Prize Drawing Numbers for Friday, Dec. 4th:</span></em></strong></p>
  <p>0-21-76-14&nbsp; $50 Visa Gift Card from American Heritage Bank</p>
  <p>Winners need to come to KWON-KYFM-KRIG-KPGM Studios. New numbers will be selected for prizes not claimed within 3 business days or Tuesday, December 8<sup>th</sup> at 5pm.</p>

  <div id="ticketnumbers">
    <h2>Green Country Christmas Ticket Numbers</h2>
    <p>0-99-88-77 Grand Finale Cash Prize from Bartlesville Radio</p>
  </div>
</div>
</body>
</html>
"""


def test_parse_winning_numbers_html():
    parsed = parse_winning_numbers_html(SAMPLE_HTML)
    entries = parsed["entries"]
    assert len(entries) == 5
    assert parsed["drawings_count"] == 3

    first = entries[0]
    assert first["digits"] == "0328046"
    assert first["formatted"] == "0-32-80-46"
    assert first["drawing_label"] == "Daily Prize Drawing Numbers for Monday, Dec. 7th"
    assert first["prize"] == "Rechargeable Guardian Flashlight"
    assert first["sponsor"] == "Action Communications"
    assert "Wednesday, December 9 th at 5pm." in first["claim_deadline"] or "December 9" in first["claim_deadline"]

    fourth = entries[3]
    assert fourth["digits"] == "0217614"
    assert fourth["drawing_label"] == "Daily Prize Drawing Numbers for Friday, Dec. 4th"
    assert "December 8" in fourth["claim_deadline"]

    finale = entries[4]
    assert finale["digits"] == "0998877"
    assert finale["drawing_label"] == "Green Country Christmas Ticket Numbers"
    assert finale["prize"] == "Grand Finale Cash Prize"
    assert finale["sponsor"] == "Bartlesville Radio"
