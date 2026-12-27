FROM php:8.2-apache

ENV PORT=10000

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libfreetype6-dev \
        libjpeg62-turbo-dev \
        libonig-dev \
        libpng-dev \
        libpq-dev \
        libzip-dev \
    && docker-php-ext-configure gd --with-freetype --with-jpeg \
    && docker-php-ext-install -j"$(nproc)" \
        exif gd mbstring mysqli pdo_mysql pdo_pgsql zip \
    && a2enmod headers rewrite \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /var/www/html

COPY . /var/www/html/

RUN mkdir -p /var/www/html/uploads \
    && chown -R www-data:www-data /var/www/html \
    && chmod -R 755 /var/www/html \
    && chmod 750 /var/www/html/uploads \
    && printf '\nDirectoryIndex index.html index.php\n' >> /etc/apache2/apache2.conf \
    && sed -ri 's/AllowOverride None/AllowOverride All/' /etc/apache2/apache2.conf

COPY docker/apache-entrypoint.sh /usr/local/bin/gaihp-apache-entrypoint
RUN chmod 755 /usr/local/bin/gaihp-apache-entrypoint

EXPOSE 10000

CMD ["gaihp-apache-entrypoint"]
