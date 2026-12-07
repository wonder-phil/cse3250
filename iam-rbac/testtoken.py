import jwt
import datetime
SECRET_KEY = "a_very_long_and_secure_secret_key_32bytes!"

payload = {
    "user_id": 1,
    "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=15)
}

token = jwt.encode(payload, SECRET_KEY, algorithm="HS256")

print(token)
#####​

decoded = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])

print(decoded)