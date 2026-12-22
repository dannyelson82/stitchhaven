# AI agents and scripts

An AI assistant can use StitchHaven as you: list your charts and how far you are, turn
a picture into a chart, and edit charts (stitches, half stitches, backstitch, knots and
the key). It uses your own **API key**, so it sees only your charts, and it can't change
passwords or accounts.

## Get your API key

1. Open **Settings**.
2. Under **API key for AI agents**, tap **Create API key**.
3. Tap **Copy**. The key is shown only once. Keep it secret, like a password.

Each person in StitchHaven has their own key.

- **Replace API key** makes a new key; anything using the old one stops working.
- **Remove API key** turns it off.
- If an admin disables your account, your key stops working too.

## Connect an assistant (MCP)

StitchHaven's MCP address is your StitchHaven address followed by `/mcp`, for example
`http://192.168.1.20:8080/mcp`. The assistant must send the key as
`Authorization: Bearer <your key>`.

For **Claude Code**, on the computer where it runs:

1. Open a terminal.
2. Type this on one line, with your address and key, and press Enter:
   `claude mcp add --transport http stitchhaven http://192.168.1.20:8080/mcp --header "Authorization: Bearer sth_your_key"`
3. Start Claude Code and ask, for example: "Make a cross-stitch chart from this
   picture, 120 stitches wide, on white Aida" or "On my fox chart, change DMC 310 to
   DMC 3371".

Other assistants that speak MCP over HTTP work the same way: give them the address and
the `Authorization` header.

## What the assistant can and can't do

- It makes charts the same way as **Create**: it can choose the size, fabric, number of
  colours, background removal and outlines, look at the three versions and start the
  best one. The chart appears in your library like any other.
- It can edit any of your charts. If an edit would clear stitches you've already
  marked, it stops and has to ask you first.
- Every edit is in the audit log as `pattern.edited` by `api_key:<your name>`.
- It can't delete charts, and it can't see other people's charts.
