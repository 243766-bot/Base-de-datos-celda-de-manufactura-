-- WMS ASRS - Esquema MySQL (compatible con MySQL 8 y MariaDB)
CREATE DATABASE IF NOT EXISTS wms_asrs
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE wms_asrs;

-- 1) Piezas (chapitas de madera)
CREATE TABLE IF NOT EXISTS piezas (
    id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    codigo      VARCHAR(50) NULL,                    -- ej. texto grabado con el laser
    creada_en   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2) Casilleros de la estanteria en arco (1 a 10)
CREATE TABLE IF NOT EXISTS casilleros (
    id            TINYINT UNSIGNED PRIMARY KEY,      -- numero de casillero
    estado        ENUM('LIBRE','OCUPADO','RESERVADO','FALLA') NOT NULL DEFAULT 'LIBRE',
    pieza_id      INT UNSIGNED NULL,
    hora_entrada  DATETIME NULL,
    -- Coordenadas de calibracion (las llena Emanuel tras medir el SCARA)
    theta1_deg    DECIMAL(7,3) NULL,
    theta2_deg    DECIMAL(7,3) NULL,
    z_mm          DECIMAL(7,3) NULL,
    CONSTRAINT fk_casillero_pieza FOREIGN KEY (pieza_id) REFERENCES piezas(id)
) ENGINE=InnoDB;

-- 3) Historial de movimientos (trazabilidad)
CREATE TABLE IF NOT EXISTS movimientos (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    casillero_id  TINYINT UNSIGNED NOT NULL,
    pieza_id      INT UNSIGNED NULL,
    tipo          ENUM('ENTRADA','SALIDA') NOT NULL,
    fecha_hora    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    origen        VARCHAR(20) NULL,                  -- 'HMI', 'AUTO', 'PRUEBA'
    CONSTRAINT fk_mov_casillero FOREIGN KEY (casillero_id) REFERENCES casilleros(id),
    CONSTRAINT fk_mov_pieza     FOREIGN KEY (pieza_id)     REFERENCES piezas(id)
) ENGINE=InnoDB;

-- Los 10 casilleros iniciales
INSERT IGNORE INTO casilleros (id) VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10);
