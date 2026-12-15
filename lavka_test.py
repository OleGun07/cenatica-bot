import requests

url = "https://lavka.yandex.ru/"

try:
    response = requests.get(
        url,
        timeout=20,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    print("Статус:", response.status_code)
    print("Размер ответа:", len(response.text))
    print("Доступ к сайту:", response.status_code == 200)

except Exception as error:
    print("Ошибка:", error)
