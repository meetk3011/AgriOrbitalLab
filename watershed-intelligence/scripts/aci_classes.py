
def classify_landcover(code):
    """
    Description:

    Parameters
    ----------
    :param code: INSERT DESCRIPTION
    :type code: type

    .
    """

    code = int(code)

    if code in (0, 10):
        return "Excluded"

    elif code == 35 or 120 <= code <= 199:
        return "Agriculture"

    elif code in (200, 210, 220, 230):
        return "Forest"

    elif code == 20:
        return "Water"

    elif code == 34:
        return "Urban/developed"

    elif code == 80:
        return "Wetland"

    elif code == 85:
        return "Peatland"

    elif code == 110:
        return "Grassland"

    elif code == 50:
        return "Shrubland"

    elif code == 60:
        return "Burnt area"

    elif code == 30:
        return "Barren land"

    else:
        return "Unassigned"
