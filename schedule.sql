SELECT t.name AS technician, s.slot || ':00' AS start_time, c.name AS customer, v.reason
FROM schedule s JOIN technicians t ON t.id=s.tech
JOIN visits v ON v.id=s.visit JOIN customers c ON c.id=v.customer
WHERE s.day = CURRENT_DATE + 1 AND s.dispatch
ORDER BY t.name, s.slot;
