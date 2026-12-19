# Use it away from home and offline

iPhone and iPad only allow a web app to work **offline** (and install properly to the
home screen) when it's opened over **HTTPS**. Over plain `http://` StitchHaven works,
but only while it can reach your server.

## Recommended: Tailscale Serve

Tailscale gives your devices a private network and real HTTPS certificates. Nothing is
opened to the internet.

1. Install Tailscale on your server (on Unraid: the Tailscale plugin) and on your iPhone
   and iPad, signed in to the same account.
2. On the server, turn on HTTPS for your tailnet in the Tailscale admin console
   (**DNS** → **HTTPS Certificates** → **Enable**).
3. On the server, run: `tailscale serve --bg --https=7373 http://localhost:7373`
   (or set it up in the Unraid Tailscale plugin's Serve settings).
4. On your iPhone, open `https://<your-server-name>.<your-tailnet>.ts.net:7373/` in
   Safari, sign in, then **Share** → **Add to Home Screen**.
5. Tell StitchHaven to trust Tailscale Serve, so it knows the connection is HTTPS and
   marks its cookies secure:
   1. In Unraid, open StitchHaven's **Logs**. Look for a line that starts with
      `Ignoring X-Forwarded-* headers from` followed by an address (often the Docker
      gateway, such as `172.17.0.1`).
   2. Edit the container, show **advanced** settings, and put that address in
      **Trusted proxies**. Click **Apply**.

## A reverse proxy with a real certificate

Nginx Proxy Manager, SWAG or similar work too. Point a hostname with a valid
certificate at port 7373, and put the proxy's IP address in **Trusted proxies**.

## Not recommended: a public tunnel

Publishing StitchHaven on the internet (for example through a Cloudflare tunnel) is
possible but not recommended. If you do it, finish setup first and use a strong
password.
