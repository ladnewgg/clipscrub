#!/usr/bin/python3
"""Writes fake-secrets.txt, a long file of made-up secrets in many formats, or checks clipscrub on it.

    make_samples.py                  write the file
    make_samples.py --check PROGRAM  report every secret that survives, and every harmless line that changes

Every value is random or invented; none of them opens anything. The seed is fixed, so the file is always the same.
"""
import base64
import os
import random
import string
import subprocess
import sys

R = random.Random(20261228)
B62 = string.ascii_letters + string.digits
URL = B62 + "-_"
HEX = "0123456789abcdef"
UP = string.ascii_uppercase + string.digits


def r(n, chars=B62):
    # At least one digit and one letter of each case where the alphabet has them, as real keys nearly always do.
    while True:
        s = "".join(R.choice(chars) for _ in range(n))
        if n < 12 or (any(c.isdigit() for c in s) and s[0].isalnum() and s[-1].isalnum()):
            return s


def b64(n):
    return base64.b64encode(R.randbytes(n)).decode()


def jwt():
    enc = lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")
    return f"{enc('{\"alg\":\"HS256\",\"typ\":\"JWT\"}')}.{enc('{\"sub\":\"1234567890\",\"name\":\"Demo\"}')}.{r(43, URL)}"


def pem(kind, lines=6):
    return "\n".join([f"-----BEGIN {kind}-----"] + [b64(48) for _ in range(lines)] + [f"-----END {kind}-----"])


def card(prefix, n=16):
    d = [int(c) for c in prefix] + [R.randrange(10) for _ in range(n - 1 - len(prefix))]
    total = sum(x if i % 2 else (x * 2 - 9 if x > 4 else x * 2) for i, x in enumerate(reversed(d)))
    return "".join(map(str, d)) + str(-total % 10)


# (section, [(text with {} where the secret goes, secret)])
def sections():
    pw = lambda: R.choice(["Winter", "Falcon", "Maple", "Orbit"]) + r(5) + R.choice("!#%*") + str(R.randrange(10, 99))
    c1, c2, c3 = card("4539"), card("5412"), card("3782", 15)
    key = pem("RSA PRIVATE KEY")
    return [
        ("API keys with a known prefix", [
            ("OpenAI project     {}", "sk-proj-" + r(48, URL)),
            ("OpenAI classic     {}", "sk-" + r(48)),
            ("Anthropic          {}", "sk-ant-api03-" + r(93, URL)),
            ("OpenRouter         {}", "sk-or-v1-" + r(64, HEX)),
            ("Groq               {}", "gsk_" + r(52)),
            ("xAI                {}", "xai-" + r(80)),
            ("Perplexity         {}", "pplx-" + r(48)),
            ("ElevenLabs         {}", "sk_" + r(48, HEX)),
            ("Tavily             {}", "tvly-dev-" + r(32)),
            ("Hugging Face       {}", "hf_" + r(34)),
            ("Replicate          {}", "r8_" + r(37)),
            ("GitHub classic     {}", "ghp_" + r(36)),
            ("GitHub fine        {}", "github_pat_" + r(22) + "_" + r(59)),
            ("GitLab             {}", "glpat-" + r(20, URL)),
            ("AWS key id         {}", "AKIA" + r(16, UP)),
            ("Google             {}", "AIza" + r(35, URL)),
            ("Google OAuth       {}", "ya29." + r(80, URL)),
            ("Google refresh     {}", "1//0" + r(60, URL)),
            ("Google client      {}", "GOCSPX-" + r(28, URL)),
            ("Stripe live        {}", "sk_live_" + r(24)),
            ("Stripe restricted  {}", "rk_live_" + r(24)),
            ("Stripe webhook     {}", "whsec_" + r(32)),
            ("Slack bot          {}", f"xoxb-{R.randrange(10**11, 10**12)}-{R.randrange(10**11, 10**12)}-{r(24)}"),
            ("Slack user         {}", f"xoxp-{R.randrange(10**11, 10**12)}-{r(32, HEX)}"),
            ("SendGrid           {}", "SG." + r(22, URL) + "." + r(43, URL)),
            ("Mailgun            {}", "key-" + r(32, HEX)),
            ("Shopify            {}", "shpat_" + r(32, HEX)),
            ("Shopify custom     {}", "shpca_" + r(32, HEX)),
            ("npm                {}", "npm_" + r(36)),
            ("PyPI               {}", "pypi-AgEIcHlwaS5vcmc" + r(120, URL)),
            ("Docker Hub         {}", "dckr_pat_" + r(27, URL)),
            ("DigitalOcean       {}", "dop_v1_" + r(64, HEX)),
            ("Netlify            {}", "nfp_" + r(36)),
            ("Heroku             {}", "HRKU-" + r(60, URL)),
            ("Linear             {}", "lin_api_" + r(40)),
            ("Notion             {}", "ntn_" + r(46)),
            ("Notion old         {}", "secret_" + r(43)),
            ("Figma              {}", "figd_" + r(40, URL)),
            ("Postman            {}", "PMAK-" + r(24, HEX) + "-" + r(34, HEX)),
            ("New Relic          {}", "NRAK-" + r(27, UP)),
            ("Tailscale          {}", "tskey-auth-" + r(12) + "-" + r(32)),
            ("Vault              {}", "hvs." + r(90, URL)),
            ("Supabase           {}", "sbp_" + r(40, HEX)),
            ("Sentry             {}", "sntrys_" + r(80, B62)),
            ("Grafana            {}", "glsa_" + r(32) + "_" + r(8, HEX)),
            ("Databricks         {}", "dapi" + r(32, HEX)),
            ("Telegram bot       {}", f"{R.randrange(10**9, 10**10)}:AA" + r(33, URL)),
            ("age                {}", "AGE-SECRET-KEY-1" + r(58, UP)),
            ("JWT                {}", jwt()),
        ]),
        (".env", [
            ("DATABASE_PASSWORD={}", pw()),
            ("export STRIPE_SECRET_KEY=\"{}\"", "sk_test_" + r(24)),
            ("MY_SERVICE_API_KEY='{}'", r(32, HEX)),
            ("AWS_SECRET_ACCESS_KEY={}", b64(30)),
            ("SECRET_KEY_BASE={}", r(128, HEX)),
            ("SMTP_PASS={} # mail relay", pw()),
            ("DATABASE_URL=postgresql://app:{}@db.example.com:5432/shop", r(18)),
            ("REDIS_URL=redis://:{}@cache.example.com:6379/0", r(20)),
        ]),
        ("JSON", [
            ('{{"username": "demo", "password": "{}"}}', pw()),
            ('{{"apiKey":"{}","region":"eu"}}', r(40)),
            ('  "private_key_id": "x", "client_secret": "{}",', r(32, URL)),
            (r'"body": "{{\"access_token\":\"{}\",\"ttl\":3600}}"', r(40)),
        ]),
        ("YAML, TOML and INI", [
            ("  password: {}", pw()),
            ("  apiToken: \"{}\"", r(40, HEX)),
            ("    client-key-data: {}", b64(60)),
            ("auth_token = \"{}\"", r(36)),
            ("aws_secret_access_key = {}", b64(30)),
            ("[db] passwd={}", pw()),
            ("//registry.npmjs.org/:_authToken={}", r(36)),
        ]),
        ("XML and .NET", [
            ("<password>{}</password>", pw()),
            ("<ns:ApiKey type=\"live\">{}</ns:ApiKey>", r(32, HEX)),
            ("<clientSecret><![CDATA[{}]]></clientSecret>", r(24) + "&<x"),
            ('<add key="PaymentApiKey" value="{}" />', r(32)),
            ('<input type="hidden" name="csrf_token" value="{}">', r(32)),
            ("Server=db1;Database=shop;User Id=sa;Password={};Encrypt=true", pw()),
            ("DefaultEndpointsProtocol=https;AccountName=demo;AccountKey={};EndpointSuffix=core.windows.net", b64(64)),
        ]),
        ("Source code", [
            ("const apiKey = '{}';", r(32)),
            ("api_key: str = \"{}\"", r(32, HEX)),
            ("String dbPassword = \"{}\";", pw()),
            ("client = Client(token=\"{}\", timeout=3)", r(30)),
            ("define('DB_PASSWORD', '{}');", pw()),
            ("os.environ.setdefault(\"API_TOKEN\", \"{}\")", r(32)),
            ("config[\"secret\"] = \"{}\"", r(24)),
            ("secret := `{}`", r(28)),
            ("'password' => '{}',", pw()),
            ("$pw = ConvertTo-SecureString \"{}\" -AsPlainText -Force", pw()),
        ]),
        ("Shell commands", [
            ("curl -u admin:{} https://api.example.com/v1/users", pw()),
            ("curl --user 'admin:{}' https://api.example.com", pw()),
            ("curl -H 'X-API-Key: {}' https://api.example.com", r(32, HEX)),
            ("curl -H \"Authorization: Bearer {}\" https://api.example.com", r(40)),
            ("mysql -u root -p{} shop", r(14)),
            ("sshpass -p {} ssh demo@example.com", r(12)),
            ("docker login -u demo --password {} registry.example.com", r(16)),
            ("vault login --token={}", r(26)),
            ("ENV API_TOKEN {}", r(32)),
            ("set -x GITLAB_TOKEN {}", r(30)),
        ]),
        ("HTTP", [
            ("Authorization: Basic {}", base64.b64encode(b"admin:" + r(12).encode()).decode()),
            ("Authorization: Token {}", r(40, HEX)),
            ("PRIVATE-TOKEN: {}", r(20)),
            ("Ocp-Apim-Subscription-Key: {}", r(32, HEX)),
            ("Set-Cookie: sessionid={}; HttpOnly; Path=/", r(32)),
            ("GET /v1/data?api_key={}&page=2", r(32, HEX)),
            ("https://example.com/reset?user=4&token={}", r(24)),
            ("https://demo.blob.core.windows.net/c/f?sv=2024-01-01&sig={}", r(43) + "%3D"),
            ("https://hooks.slack.com/services/{}", f"T{r(8, UP)}/B{r(8, UP)}/{r(24)}"),
            ("https://discord.com/api/webhooks/{}", f"{R.randrange(10**17, 10**18)}/{r(68, URL)}"),
            ("git clone https://{}@github.com/demo/app.git", r(40)),
            ("otpauth://totp/Demo:me?secret={}&issuer=Demo", r(32, string.ascii_uppercase + "234567")),
        ]),
        ("Databases and dotfiles", [
            ("CREATE USER demo IDENTIFIED BY '{}';", pw()),
            ("ALTER ROLE demo WITH PASSWORD '{}';", pw()),
            ("machine api.example.com login demo password {}", r(16)),
            ("db.example.com:5432:shop:demo:{}", r(16)),
            ("mongodb+srv://demo:{}@cluster0.example.net/shop", r(16)),
        ]),
        ("Private keys", [
            ("{}", key),
            ("{}", pem("OPENSSH PRIVATE KEY")),
            ("{}", pem("EC PRIVATE KEY", 3)),
            ("{}", pem("PGP PRIVATE KEY BLOCK")),
            ('"private_key": "{}"', pem("PRIVATE KEY", 4).replace("\n", "\\n")),
        ]),
        ("Notes and chat", [
            ("Hi, the wifi password: {}", r(12)),
            ("Mot de passe : {}", pw()),
            ("mdp = {}", pw()),
            ("Passphrase: \"{}\"", "correct horse battery staple"),
            ("card {} exp 09/29", " ".join(c1[i:i + 4] for i in range(0, 16, 4))),
            ("card {}", c2),
            ("amex {}", f"{c3[:4]} {c3[4:10]} {c3[10:]}"),
        ]),
        ("GUESS: only click mode can find these", [
            ("use {} for the demo", r(40)),
            ("build {} done", r(44)),
        ]),
    ]


HARMLESS = """\
commit 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b
id: 123e4567-e89b-12d3-a456-426614174000
"integrity": "sha512-z4PhNX7vuL3xVChQ1m2AB9Yg5AULVxXcg/SpIdNs6c5H0NE8XYXysP+DGNKHfuwvY7kxvUdBeoGlODJ6+SfaPg=="
password: string
const token = getToken();
token = os.environ["API_TOKEN"]
API_KEY=${API_KEY}
"required": ["username", "password", "token"]
max_tokens: 4096
<password></password>
<label for="password">Password</label>
curl https://example.com/docs
docker run -u 1000:1000 alpine
ssh -p 2222 demo@example.com
SELECT name FROM users WHERE id = 4;
app/main.py:120:8: E501 line too long
2026-12-28T10:15:00Z started in 1200 ms
git@github.com:demo/app.git
The login page asks for a password and a token.
Order 1234 5678 9012 3456 shipped
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 demo@example.com
"""


def build():
    parts = ["# Made-up secrets for testing clipscrub. Every value is random or invented; none of them opens anything.\n"]
    secrets = []
    for name, rows in sections():
        parts.append(f"\n## {name}\n")
        for text, secret in rows:
            parts.append(text.format(secret) + "\n")
            secrets.append((name, text, secret))
    parts.append("\n## Harmless: nothing below should change\n" + HARMLESS)
    return "".join(parts), secrets


def check(program):
    text, secrets = build()
    bad = 0
    for args in ([], ["--known"]):
        out = subprocess.run([program, "filter", *args], input=text, capture_output=True, text=True, check=True).stdout
        mode = "auto " if args else "click"
        want = [s for s in secrets if not (args and s[0].startswith("GUESS"))]
        lost = [s for s in want if s[2] in out or any(p in out for p in s[2].split() if len(p) > 11)]
        for _, line, _ in lost:
            print(f"{mode} MISSED   {line.strip()}")
        kept = out[out.index("## Harmless"):]
        changed = [line for line in HARMLESS.splitlines() if line not in kept.splitlines()]
        for line in changed:
            print(f"{mode} CHANGED  {line}")
        print(f"{mode}: {len(want) - len(lost)} of {len(want)} secrets removed, {len(changed)} harmless lines changed")
        bad += len(lost) + len(changed)
    return bad


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        sys.exit(1 if check(sys.argv[2]) else 0)
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fake-secrets.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(build()[0])
    print(f"wrote {path}")
