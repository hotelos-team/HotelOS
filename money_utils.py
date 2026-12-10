def add_rupee_fields(data):
    if isinstance(data, list):
        return [add_rupee_fields(item) for item in data]

    if isinstance(data, dict):
        result = {}

        for key, value in data.items():
            result[key] = add_rupee_fields(value)

            if key.endswith("_paise"):
                rupee_key = key.removesuffix("_paise") + "_rupees"

                if value is None:
                    result[rupee_key] = None
                elif type(value) is int:
                    sign = "-" if value < 0 else ""
                    whole, fraction = divmod(abs(value), 100)
                    result[rupee_key] = f"{sign}{whole}.{fraction:02d}"

        return result

    return data