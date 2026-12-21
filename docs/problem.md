# Problem research

## Context

CETYS Universidad's Mexicali campus has about **60 recycling bins** from the
Recicali program, with separate modules for paper, cardboard, plastic and metal.
Even so, these bins regularly fill up with mixed waste: food, drinks with liquid
still in them and landfill trash mixed in with clean recyclables. A contaminated
batch gets rejected by the recycler and goes to landfill.

The problem is worst in high-traffic areas (cafeteria, high-school plaza,
main esplanade, library entrance) during class changes (9:00–14:00) and lunch
breaks (12:00–14:30).

## Survey (n = 100 students)

Question: *"Do you put your waste in the correct bin? If not, why?"*

| Answer | Count | % |
|---|---|---|
| Yes | 46 | 46% |
| No | 54 | 54% |

Reasons given by the 54 "No" answers:

| Reason | Count | % of total | % of "No" |
|---|---|---|---|
| Confusion about what goes where (unclear labels, unsure about materials) | 18 | 18% | 33.3% |
| Lack of interest / habit | 13 | 13% | 24.1% |
| Missing infrastructure (bins too far, full or broken) | 12 | 12% | 22.2% |
| In a hurry between classes | 8 | 8% | 14.8% |
| Distrust ("the truck mixes everything anyway") | 3 | 3% | 5.6% |

**Original response sheets** (student names redacted for privacy). Each row is one student, with the answer *Sí* (yes) or *No*:

| Sheet 1 (1–34) | Sheet 2 (35–71) | Sheet 3 (72–100) |
|:---:|:---:|:---:|
| <img src="images/survey-responses-1.png" width="250" alt="Survey response sheet 1"> | <img src="images/survey-responses-2.png" width="250" alt="Survey response sheet 2"> | <img src="images/survey-responses-3.png" width="250" alt="Survey response sheet 3"> |

**Takeaway:** the top reasons (confusion and hurry) can't be fixed with more
signage. SortDrop takes the sorting decision away from the user: the bin decides the category.

## Who is affected

- **Students:** confusing labels and no automation at the point of disposal.
- **Cleaning staff:** extra work handling bags contaminated with liquids.
- **Campus administration:** pays to send potentially recyclable material to landfill.
- **Partner recyclers:** reject batches with high organic or liquid contamination.

## Comparable data from other campuses

- **UABC Mexicali:** more than 80% of students intend to recycle, and more than 65%
  of campus waste is recoverable, yet less than 15% is formally recycled because of
  mixing at the bin (Armijo de Vega et al., 2008).
- **UNAM Ciudad Universitaria:** around 15.5 t/day of waste, with less than 15% actually
  recycled (COUS, 2023; PUES, 2020).

## Alternatives considered

| Option | Verdict |
|---|---|
| Sensor-only bin (inductive, weight, optical) | Can't tell paper from cardboard from plastic reliably |
| Awareness campaign (workshops, rewards) | Useful complement, but depends on changing habits long-term |
| **Camera + AI sorting bin** | **Selected.** Works even when the user doesn't know or doesn't care |

## References

- Armijo de Vega, C., Ojeda Benítez, S., & Ramírez Barreto, M. E. (2008). Solid waste characterization and recycling potential for a university campus. *Waste Management, 28*(1), S21–S26. https://doi.org/10.1016/j.wasman.2008.03.022
- COUS (2023). *Residuos en Ciudad Universitaria: Situación en la UNAM.* https://cous.sdi.unam.mx/campus-sustentables/residuos/situacion-en-la-unam
- PUES (2020). *Diagnóstico de generación y manejo de residuos sólidos en Ciudad Universitaria.* UNAM.
- Maldonado, L. (2006). Reducción y reciclaje de residuos sólidos urbanos en centros de educación superior. *Ingeniería, 10*(1), 59–68.
- Ling, L., Chen, Y., & Li, Z. (2026). WCD-YOLO: A waste classification detection model. *Journal of Environmental Management, 398*, 128601. https://doi.org/10.1016/j.jenvman.2026.128601
- CETYS Universidad. *¡Únete y Recicla con Recicali!* https://www.cetys.mx/noticias/nete-y-recicla-con-recicali/
