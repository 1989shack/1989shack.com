
server {
    listen 80;
    listen [::]:80;

    server_name 1989shack.com www.1989shack.com;

    root /var/www/1989shack.com;
    index index.html;

    # Keep Supabase paths protected (Netlify equivalent)
    location ^~ /supabase/ {
        return 404;
    }

    location / {
        try_files $uri $uri/ =404;
    }
}
