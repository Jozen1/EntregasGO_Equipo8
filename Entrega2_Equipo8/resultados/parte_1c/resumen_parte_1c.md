### Parámetros comprometidos para la Entrega 2

- **Merma ρℓ:** L1 = 1.92 % (conservador 1.92 %), producir 1.0196 cajas por caja vendible; L2 = 2.60 % (conservador 3.11 %), producir 1.0267 cajas por caja vendible.
- **Sobrellenado:** 0.5 L = 5.72 mL/botella → 0.0686 L de jarabe extra por caja; 1.5 L = 4.60 mL/botella → 0.0276 L de jarabe extra por caja; 3 L = 8.50 mL/botella → 0.0340 L de jarabe extra por caja.
- **Pronóstico d̂ᵢₜ:** 174,381 cajas en 13 semanas (semana pico t = 11); modelo ETS_AdAA con reconciliación MO.
- **σ̂ᵢ,ₕ:** entre 106 y 738 cajas; varía por SKU y por horizonte, por lo que el stock de seguridad debe usar σ̂ᵢ,ₕ (o el σ del error acumulado en el lead time, C5), no un valor único.
- **Carga de referencia:** la merma agrega 4,114 cajas a envasar y el sobrellenado 8,201 L de jarabe en el horizonte, si se produjera exactamente el pronóstico.

**Supuestos que viajan con la tabla:** ρℓ excluye el evento especial de la semana 8 de L2 (usar el conservador en sensibilidad); el sobrellenado corresponde al régimen actual y desaparece si se recentra el llenador (sección 4 de 1A); d̂ estima demanda (no ventas), con censura corregida; σ̂ proviene de errores fuera de muestra del desarrollo y su cobertura se verificó en la prueba externa (1B).