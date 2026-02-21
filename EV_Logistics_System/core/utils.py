import math

def euclidean_distance(pos1, pos2):
    """
    计算两点间的欧氏距离
    pos1, pos2: tuple (x, y)
    """
    return math.sqrt((pos1[0] - pos2[0])**2 + (pos1[1] - pos2[1])**2)



