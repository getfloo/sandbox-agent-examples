from shipping import shipping_cents

for subtotal, expected in [(4999, 599), (5000, 0), (5001, 0)]:
    actual = shipping_cents(subtotal)
    assert actual == expected, (subtotal, expected, actual)
print("3 cases passed")
