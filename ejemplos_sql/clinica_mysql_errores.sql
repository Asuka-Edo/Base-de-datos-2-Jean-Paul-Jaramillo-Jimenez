-- Script de prueba MySQL: Clínica médica (4 tablas relacionadas + procedimiento DELIMITER + errores intencionales)

CREATE TABLE `consultorios` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `codigo` VARCHAR(20) NOT NULL UNIQUE,
    `piso` TINYINT UNSIGNED NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE `medicos` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `nombre` VARCHAR(100) NOT NULL,
    `especialidad` VARCHAR(80) NOT NULL,
    `consultorio_id` INT NOT NULL,
    FOREIGN KEY (`consultorio_id`) REFERENCES `consultorios`(`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE `pacientes` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `nombre` VARCHAR(100) NOT NULL,
    `documento` VARCHAR(30) NOT NULL UNIQUE,
    `fecha_registro` DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE `citas` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `paciente_id` INT NOT NULL,
    `medico_id` INT NOT NULL,
    `fecha_cita` DATETIME NOT NULL,
    `motivo` VARCHAR(200),
    `estado` VARCHAR(30) DEFAULT 'PROGRAMADA'
    -- Error intencional 1: falta coma antes de FOREIGN KEY
    -- Error intencional 2: referencia a tabla inexistente 'pacientez'
    FOREIGN KEY (`paciente_id`) REFERENCES `pacientez`(`id`),
    FOREIGN KEY (`medico_id`) REFERENCES `medicos`(`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DELIMITER //
CREATE PROCEDURE confirmar_cita(IN p_cita_id INT)
BEGIN
    UPDATE citas SET estado = 'CONFIRMADA' WHERE id = p_cita_id;
END //
DELIMITER ;

CALL confirmar_cita(1);

SELECT p.nombre AS paciente, m.nombre AS medico, m.especialidad, con.codigo AS consultorio, c.estado
FROM citas c
JOIN pacientes p ON c.paciente_id = p.id
JOIN medicos m ON c.medico_id = m.id
JOIN consultorios con ON m.consultorio_id = con.id;
