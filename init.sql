CREATE USER 'exporter'@'%' IDENTIFIED BY 'exporter_labo';
-- CONNECTION_ADMIN : la supervision doit pouvoir se connecter même quand les connexions sont saturées
GRANT PROCESS, REPLICATION CLIENT, SELECT, CONNECTION_ADMIN ON *.* TO 'exporter'@'%';
