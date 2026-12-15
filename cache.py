import redis

r = redis.Redis(host="localhost", port=6379, db=0, legacy_responses=False)

def push_blocked_id(id: int):
    r.rpush("AILEXYR_BLOCKS",id)
    r.ltrim("AILEXYR_BLOCKS",7,-1) # only keep it the last 7 pushed, 1st in the list is now free

def get_blocked_ids() -> list[id]:
    return [int(x) for x in r.lrange("AILEXYR_BLOCKS",0,-1)]