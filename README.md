# fileshare-app

De applicatiecode van de fileshare. De infrastructuur staat in [fileshare-infra](https://github.com/Dhuygy/fileshare-infra).

| Map | Inhoud |
|---|---|
| `api/` | `upload.py`: geeft een tijdelijke upload-URL. `confirm.py`: zet een bestand op `available` zodra het in S3 staat |
| `web/` | Flask-website met login, lijst en downloads |
| `tests/` | Tests met een nagebootste AWS (moto) |

## Een bestand uploaden

Vanuit `fileshare-infra/terraform`, in PowerShell 7:

```powershell
$url = terraform output -raw api_url
$key = aws ssm get-parameter --name /fileshare/api-key --with-decryption --query Parameter.Value --output text
$body = @{ filename = "test.txt"; description = "Mijn bestand" } | ConvertTo-Json

$r = irm $url -Method Post -Headers @{"x-api-key" = $key} -ContentType "application/json" -Body $body
$f = $r.upload.fields.psobject.Properties | % { "--form-string"; "$($_.Name)=$($_.Value)" }
curl.exe -i @f -F "file=@test.txt" $r.upload.url
```

| Antwoord | Betekenis |
|---|---|
| `201` | `id` en `upload` (URL en velden, 5 minuten geldig) |
| `400` | `filename` of `description` ontbreekt of is ongeldig |
| `401` | Verkeerde of geen `x-api-key` |

## Tests

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
```

## Uitrollen

Een push naar `main` start de pipeline. Die draait de tests en vernieuwt daarna de Lambda-code en de webservers, één server tegelijk. De infrastructuur verandert niet. De versie staat onderaan de website.

De pipeline gebruikt de GitHub-variabelen `DEPLOY_ROLE_ARN` en `ARTIFACTS_BUCKET`. Het script `github-setup.ps1` in fileshare-infra zet ze klaar.
