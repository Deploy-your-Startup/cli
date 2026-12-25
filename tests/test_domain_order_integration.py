"""GIVEN a local KonsoleH order flow, WHEN `startup hetzner domain` runs in a real
browser, THEN it picks the owner and only places the binding order when told to."""

import html
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any
from urllib.parse import parse_qs

import pytest
from click.testing import CliRunner

from cli.hetzner import config
from cli.startup import cli

CONTACTS = [
    {"first_name": "Alex", "surname": "Sample", "emails": "alex@example.com"},
    {"first_name": "Alex", "surname": "Sample", "emails": "office@example.com"},
]

ORDER_PAGE = """<html><body>
<form id="orderform" method="post" action="/order.php">
  <input type="hidden" name="step" id="step" value="1">
</form>
<script>
function selectProduct(product, id, step) {
  document.getElementById('step').value = '2';
  document.getElementById('orderform').submit();
}
</script></body></html>"""

LOOKUP_PAGE = """<html><body>
<form id="domain_lookup_form" method="post" action="/order.php">
  <input type="hidden" name="step" value="3">
  <input type="radio" id="transfer_no" name="transfer" value="no">
  <input id="search_domain" name="domain">
  <select id="tld_select" name="tld"><option value=".de">.de</option></select>
  <input type="checkbox" id="enable_nameserver" name="own_ns">
  <input id="nameserver1" name="ns1"><input id="nameserver2" name="ns2">
  <input id="nameserver3" name="ns3">
  <button type="submit" id="next_button">Weiter</button>
</form></body></html>"""

# As served in December 2026: #domain is the section heading, not the card's container.
CURRENT_ORDER_PAGE = """<html><body><div id="order">
<h1 id="domain">Domains</h1>
<div class="row"><div class="card"><h2>Domainregistrierung</h2>
  <a class="btn btn-primary btn-select" href="/orders/domain_registration">Auswählen</a>
</div></div></div></body></html>"""

CURRENT_LOOKUP_PAGE = (
    LOOKUP_PAGE.replace('action="/order.php"', 'action="/orders/validate_domain"')
    .replace(
        'id="search_domain" name="domain"',
        'id="domain_name_without_tld" name="domain_name_without_tld"',
    )
    .replace(
        'id="enable_nameserver" name="own_ns"',
        'id="custom_nameservers" name="custom_nameservers"',
    )
    .replace('value=".de">.de<', 'value=".de">.de (5,83 €)<')
    .replace(
        '<button type="submit" id="next_button">',
        '<button type="button" id="next_button" disabled>',
    )
    .replace("<form", "<kh-domain-selection><form")
    .replace(
        "</form>",
        """</form></kh-domain-selection>
<script>
// Like KonsoleH's component: leaving the name field starts a slow server check
// that disables "Weiter"; a click meanwhile is ignored, not queued.
const next = document.getElementById('next_button');
const name = document.getElementById('domain_name_without_tld');
const ready = () => { next.disabled = name.value.length === 0; };
document.getElementById('tld_select').addEventListener('change', ready);
name.addEventListener('change', async () => {
  next.disabled = true;
  await fetch('/xhr/domain.php?domainName=' + name.value + '&func=convertToPunycode');
  ready();
});
next.addEventListener('click', () => {
  if (!next.disabled) document.getElementById('domain_lookup_form').submit();
});
</script>""",
    )
)


def owner_page(contacts):
    options = "".join(
        f'<option value="">{c["first_name"]} {c["surname"]} (Person)</option>'
        for c in contacts
    )
    fills = ",".join(
        "{" + ",".join(f"{key}: '{value}'" for key, value in c.items()) + "}"
        for c in contacts
    )
    return f"""<html><body>
<form id="contacts" method="post" action="/order.php">
  <input type="hidden" name="step" value="4">
  <input type="hidden" name="owner_index" id="owner_index">
  <select id="domain_owners" name="domain_owners">
    <option value="chooseContact" selected>Bitte Kontakt wählen</option>
    <optgroup label="----">{options}</optgroup>
    <option value="createNew">Neue Kontaktadresse</option>
  </select>
  <input id="first_name"><input id="surname"><input id="emails"><input id="city">
  <button type="button" id="btnNextStep" disabled>Weiter</button>
</form>
<script>
const contacts = [{fills}];
const select = document.getElementById('domain_owners');
select.addEventListener('change', () => {{
  const contact = contacts[select.selectedIndex - 1] || {{}};
  for (const field of ['first_name', 'surname', 'emails']) {{
    document.getElementById(field).value = contact[field] || '';
  }}
  document.getElementById('city').value = contact.emails ? 'Sampletown' : '';
  document.getElementById('btnNextStep').disabled = select.value === 'chooseContact';
}});
document.getElementById('btnNextStep').addEventListener('click', () => {{
  document.getElementById('owner_index').value = select.selectedIndex;
  document.getElementById('contacts').submit();
}});
</script></body></html>"""


def summary_page(contact, leave=False):
    # Leaving the summary (another page, a reload) removes the order form but
    # orders nothing.
    script = "<script>setTimeout(() => location.href = '/', 2000)</script>"
    return f"""<html><body>{script if leave else ""}
<form method="post" name="billing_form" action="/order.php">
  <input type="hidden" name="step" value="13">
  <table class="order-summary">
    <tr><td>.de Domainregistrierung:</td><td class="prices">
      <span class="pricePeriod">jährlich</span><span class="priceFull">5,83 €</span></td></tr>
    <tr><td>Domain:</td><td>sample.de</td></tr>
    <tr><td>Kontaktperson:</td><td>{contact["first_name"]} {contact["surname"]}</td></tr>
    <tr><td>E-Mailadresse:</td><td>{html.escape(contact["emails"])}</td></tr>
  </table>
  <input type="checkbox" name="accept_terms_and_conditions" id="accept_terms_and_conditions">
</form>
<a class="btn btn-primary" href="#"
   onclick="document.forms.billing_form.submit();return false;">Zahlungspflichtig bestellen</a>
</body></html>"""


def current_summary(body):
    return (
        body.replace(
            'name="billing_form" action="/order.php"',
            'id="place_order_form" action="/orders/place_order_domain"',
        )
        .replace("accept_terms_and_conditions", "accepted_terms_and_conditions")
        # Since December 2026 the order button is a submit button in the form.
        .replace(
            """</form>
<a class="btn btn-primary" href="#"
   onclick="document.forms.billing_form.submit();return false;">Zahlungspflichtig bestellen</a>""",
            """  <button class="btn btn-primary" type="submit">Zahlungspflichtig bestellen</button>
</form>""",
        )
    )


@pytest.fixture
def konsoleh(monkeypatch, tmp_path):
    """A stand-in for Hetzner's KonsoleH order pages, reached over real HTTP."""
    state: dict[str, Any] = {
        "contacts": list(CONTACTS),
        "owner": None,
        "orders": [],
        "signed_in": True,
        "leave_summary": False,
    }
    finish_background_request = Event()

    class KonsoleH(BaseHTTPRequestHandler):
        def respond(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def redirect(self, location):
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()

        def do_GET(self):
            # Signed out, KonsoleH sends the order page through /auth.php to
            # Hetzner's sign-in host (localhost here), whose browser check
            # keeps reloading itself by script, so page loads never settle.
            # A few seconds later the user signs in and lands on the order page.
            port = state["port"]
            if self.path == "/background":
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"a")
                finish_background_request.wait(20)
            elif state.get("order_status"):
                self.send_error(state["order_status"])
            elif self.path == "/auth.php":
                state.setdefault("check_started", time.monotonic())
                self.redirect(f"http://localhost:{port}/pow")
            elif self.path == "/pow":
                signed_in = time.monotonic() - state["check_started"] > 3
                after = "/signin" if signed_in else "/pow"
                self.respond(
                    f"<script>setTimeout(() => location.replace('{after}'), 100)</script>"
                )
            elif self.path == "/signin":
                state["signed_in"] = True
                self.redirect(f"http://127.0.0.1:{port}/order.php")
            elif not state["signed_in"]:
                self.redirect("/auth.php")
            elif state.get("current_checkout"):
                if self.path.startswith("/xhr/domain.php"):
                    time.sleep(1)
                    self.respond('"ok"')
                elif self.path == "/orders":
                    self.respond(CURRENT_ORDER_PAGE)
                elif self.path == "/orders/domain_registration":
                    # Optionally only reachable from the order page's own link.
                    linked = self.headers.get("Referer", "").endswith("/orders")
                    if state.get("link_only") and not linked:
                        self.respond(CURRENT_ORDER_PAGE)
                    else:
                        self.respond(CURRENT_LOOKUP_PAGE)
                else:
                    self.send_error(404)
            elif state.get("busy_order_page"):
                self.respond(
                    ORDER_PAGE.replace(
                        "</body>", '<script>fetch("/background")</script></body>'
                    )
                )
            else:
                self.respond(ORDER_PAGE)

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            form = {
                key: values[0]
                for key, values in parse_qs(self.rfile.read(length).decode()).items()
            }
            step = form["step"]
            if step == "2":
                self.respond(LOOKUP_PAGE)
            elif step == "3":
                state["domain"] = (
                    form.get("domain") or form["domain_name_without_tld"]
                ) + form["tld"]
                state["custom_nameservers"] = form.get("custom_nameservers")
                body = owner_page(state["contacts"])
                if state.get("current_checkout"):
                    body = body.replace(
                        'action="/order.php"', 'action="/orders/validate_domain_owner"'
                    )
                    body = body.replace(
                        "addEventListener('change', () => {",
                        "addEventListener('input', () => {\n"
                        "  document.getElementById('emails').value = '';\n"
                        "  setTimeout(fillContact, 150);\n"
                        "});\nfunction fillContact() {",
                    ).replace(
                        "});\ndocument.getElementById('btnNextStep')",
                        "}\ndocument.getElementById('btnNextStep')",
                    )
                self.respond(body)
            elif step == "4":
                state["owner"] = state["contacts"][int(form["owner_index"]) - 1]
                body = summary_page(state["owner"], state["leave_summary"])
                self.respond(
                    current_summary(body) if state.get("current_checkout") else body
                )
            elif not {
                "accept_terms_and_conditions",
                "accepted_terms_and_conditions",
            }.intersection(form):
                self.respond(summary_page(state["owner"]))
            else:
                state["orders"].append((state["domain"], state["owner"]["emails"]))
                self.respond("<html><body><h2>Vielen Dank</h2></body></html>")

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), KonsoleH)
    state["port"] = server.server_port
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    root = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(config, "KONSOLEH_BASE_URL", root)
    monkeypatch.setattr(config, "KONSOLEH_ORDER_URL", root + "/order.php")
    # Playwright's bundled Chromium with a throwaway profile replaces the
    # user's Chrome; the browser itself is real.
    monkeypatch.setenv("STARTUP_BROWSER", "chromium")
    monkeypatch.setattr(config, "CHROME_USER_DATA_DIR", tmp_path / "profile")
    monkeypatch.setattr(config, "ORDER_WAIT_TIMEOUT", 3000)
    yield state
    finish_background_request.set()
    server.shutdown()
    server.server_close()
    thread.join()


def order(*args):
    return CliRunner().invoke(cli, ["hetzner", "domain", "--headless", *args])


def test_konsoleh_error_response_is_not_a_login(konsoleh):
    # GIVEN an access error served from KonsoleH's own order URL.
    konsoleh["order_status"] = 403
    # WHEN the CLI opens KonsoleH, THEN it stops with the HTTP status.
    result = order("sample.de")
    assert result.exit_code == 1
    assert "HTTP 403" in result.output
    assert "login successful" not in result.output
    assert "Press Enter to continue" not in result.output
    assert konsoleh["orders"] == []


def test_visible_checkout_works_while_network_stays_busy(konsoleh, monkeypatch):
    # GIVEN a usable order page with an unrelated long-running HTTP request.
    konsoleh["busy_order_page"] = True
    konsoleh["contacts"] = CONTACTS[:1]
    monkeypatch.setattr(config, "DEFAULT_TIMEOUT", 1500)
    # WHEN the CLI opens the domain form, THEN it reaches the price summary
    # before the background request completes and submits no unapproved order.
    result = order("sample.de")
    assert result.exit_code == 1
    assert "Order summary from Hetzner" in result.output
    assert "Press Enter to continue" not in result.output
    assert konsoleh["orders"] == []


def test_current_orders_route_reaches_price_with_default_nameservers(
    konsoleh, monkeypatch
):
    # GIVEN KonsoleH serves the new /orders route and the old route is gone.
    konsoleh["current_checkout"] = True
    konsoleh["contacts"] = CONTACTS[:1]
    monkeypatch.setattr(
        config, "KONSOLEH_ORDER_URL", config.KONSOLEH_BASE_URL + "/orders"
    )
    # WHEN the CLI opens the current Domainregistrierung entry.
    result = order("sample.de")
    # THEN it submits the lookup and shows the price without an order.
    assert result.exit_code == 1, result.output
    assert "Price:  5,83 € (jährlich)" in result.output
    assert konsoleh["domain"] == "sample.de"
    assert konsoleh["custom_nameservers"] is None
    assert konsoleh["orders"] == []


def test_domain_product_link_is_found_outside_the_domains_heading(
    konsoleh, monkeypatch
):
    # GIVEN today's order page, where #domain is only the section heading, and a
    # registration form KonsoleH serves only after its own "Auswählen" link.
    konsoleh["current_checkout"] = True
    konsoleh["link_only"] = True
    konsoleh["contacts"] = CONTACTS[:1]
    monkeypatch.setattr(
        config, "KONSOLEH_ORDER_URL", config.KONSOLEH_BASE_URL + "/orders"
    )
    # WHEN the CLI opens the domain registration.
    result = order("sample.de")
    # THEN it follows the product link and reaches the price without an order.
    assert result.exit_code == 1, result.output
    assert "did not show the product order form" not in result.output
    assert "Price:  5,83 € (jährlich)" in result.output
    assert konsoleh["orders"] == []


def test_current_checkout_matches_duplicate_names_by_email(konsoleh, monkeypatch):
    # GIVEN the new form populates fields on input and two contacts share a name.
    konsoleh["current_checkout"] = True
    monkeypatch.setattr(
        config, "KONSOLEH_ORDER_URL", config.KONSOLEH_BASE_URL + "/orders"
    )
    # WHEN the user names the second contact and authorizes the simulated order,
    # THEN the review matches that contact and exactly one order is submitted.
    result = order(
        "sample.de", "--contact-email", "office@example.com", "--confirm-order"
    )
    assert result.exit_code == 0, result.output
    assert "Order summary from Hetzner" in result.output
    assert konsoleh["owner"]["emails"] == "office@example.com"
    assert konsoleh["orders"] == [("sample.de", "office@example.com")]


def test_confirmed_order_uses_the_chosen_contact(konsoleh):
    # GIVEN two contacts with the same name but different e-mails.
    # WHEN the user names the owner and confirms the order up front.
    result = order(
        "--contact-email", "office@example.com", "--confirm-order", "sample.de"
    )
    # THEN exactly one order is placed for that owner after showing its price.
    assert result.exit_code == 0, result.output
    assert konsoleh["orders"] == [("sample.de", "office@example.com")]
    assert "Domain owner: Alex Sample <office@example.com>" in result.output
    assert "Price:  5,83 € (jährlich)" in result.output
    assert "Press Enter" not in result.output


def test_ambiguous_owner_stops_before_any_order(konsoleh):
    # GIVEN two possible owners and no terminal to ask.
    # WHEN the order is started without naming a contact.
    result = order("--confirm-order", "sample.de")
    # THEN the CLI names the contacts to choose from and orders nothing.
    assert result.exit_code == 1
    assert "alex@example.com, office@example.com" in result.output
    assert "--contact-email" in result.output
    assert konsoleh["orders"] == []


def test_unknown_contact_is_rejected(konsoleh):
    # GIVEN the existing contacts.
    # WHEN the user names an e-mail no contact uses.
    result = order("--contact-email", "nobody@example.com", "sample.de")
    # THEN the order stops before the summary.
    assert result.exit_code == 1
    assert "No KonsoleH contact uses nobody@example.com" in result.output
    assert konsoleh["owner"] is None


def test_unconfirmed_order_waits_for_the_browser(konsoleh):
    # GIVEN a single contact, chosen automatically.
    konsoleh["contacts"] = CONTACTS[:1]
    # WHEN the order runs unattended without --confirm-order and nobody orders.
    result = order("sample.de")
    # THEN the summary is shown, nothing is ordered and the wait times out.
    assert result.exit_code == 1
    assert "Domain owner: Alex Sample <alex@example.com>" in result.output
    assert "Price:  5,83 € (jährlich)" in result.output
    assert "No order was placed before the timeout." in result.output
    assert konsoleh["orders"] == []


def test_signed_out_user_signs_in_before_the_order(konsoleh, monkeypatch):
    # GIVEN no saved KonsoleH session, so the order page passes through
    # Hetzner's script-driven sign-in redirects.
    konsoleh["signed_in"] = False
    konsoleh["contacts"] = CONTACTS[:1]
    monkeypatch.setattr(config, "DEFAULT_TIMEOUT", 1000)
    # WHEN the order runs and the user signs in.
    result = order("--confirm-order", "sample.de")
    # THEN the CLI waits for the sign-in instead of failing, then orders.
    assert result.exit_code == 0, result.output
    assert "Please log in via the browser" in result.output
    assert konsoleh["orders"] == [("sample.de", "alex@example.com")]


def test_leaving_the_summary_is_not_an_order(konsoleh):
    # GIVEN a summary page the user leaves without ordering.
    konsoleh["contacts"] = CONTACTS[:1]
    konsoleh["leave_summary"] = True
    # WHEN the order waits for the browser.
    result = order("sample.de")
    # THEN the CLI does not report an order and nothing was ordered.
    assert result.exit_code == 1
    assert "placed." not in result.output
    assert "No order was placed before the timeout." in result.output
    assert konsoleh["orders"] == []
