"""A page that refuses to continue until a person types something back.

It stands in for the real thing. The bot is not allowed to solve it, so the
job stops and waits, which is the behaviour a real product needs and the
reason this file exists at all.
"""

from __future__ import annotations

STUB_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Stub verification gate</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 3rem auto; max-width: 34rem; }}
  .box {{ border: 1px solid #ccc; padding: 1.25rem; border-radius: 8px; }}
  .code {{
    font-family: ui-monospace, monospace; font-size: 1.6rem; letter-spacing: .35em;
    background: repeating-linear-gradient(45deg, #eee, #eee 4px, #f7f7f7 4px, #f7f7f7 8px);
    padding: .6rem 1rem; display: inline-block; transform: skewX(-8deg);
  }}
  input {{ font-size: 1rem; padding: .4rem; width: 8rem; }}
  button {{ font-size: 1rem; padding: .45rem 1rem; }}
  .ok {{ color: #1a7f37; font-weight: 600; }}
</style>
</head>
<body data-needs-human="1">
  <div class="box">
    <h1>One more step</h1>
    <p>Type the code shown below to continue.</p>
    <p><span class="code">{code}</span></p>
    <p>
      <label for="code">Code</label><br>
      <input id="code" name="code" autocomplete="off">
      <button type="button" id="go">Continue</button>
    </p>
    <p id="status"></p>
  </div>
<script>
  document.getElementById('go').addEventListener('click', () => {{
    const typed = document.getElementById('code').value.trim().toUpperCase();
    const expected = "{code}";
    if (typed === expected) {{
      document.body.setAttribute('data-cleared', '1');
      document.body.removeAttribute('data-needs-human');
      document.getElementById('status').className = 'ok';
      document.getElementById('status').textContent = 'Cleared. You can close this.';
    }} else {{
      document.getElementById('status').textContent = 'That does not match. Try again.';
    }}
  }});
</script>
</body>
</html>
"""


def render(code: str) -> str:
    """Render the stub gate with a given code.

    Args:
        code: The four characters a human has to type back.

    Returns:
        A complete HTML document.
    """
    return STUB_HTML.format(code=code)
