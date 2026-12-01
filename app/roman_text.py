"""Roman Urdu for every sentence in the app map. check_map fails the build when one is missing."""

TEXT = {
    'Owner: sales, profit, drawer cash, debts, shop status; staff: own shift and sales':
        'Owner: sale, munafa, galla, udhaar aur dukan ka haal; staff: apni shift aur apni sale',
    'start selling':
        'sale shuru karein',
    'open Products':
        'Products kholein',
    'open Past sales':
        'Past sales kholein',
    'type or speak requests':
        'likh kar ya bol kar poochein',
    'hear the reply':
        'jawab sunein',
    'send':
        'bhej dein',
    'do the proposed change':
        'tajweez kiya hua kaam karein',
    'drop it':
        'rehne dein',
    'ask for approval':
        'ijazat maangein',
    'refresh access':
        'ijazat dobara check karein',
    'online server only':
        'sirf online server par',
    'choose reply language, listening and speaking':
        'jawab ki zaban, sunna aur bolna chunein',
    'get free listening, once':
        'muft sunne ka model ek baar download karein',
    'business approval, shops and bill, who may use the assistant':
        'business ki ijazat, dukanein aur bill, aur kaun assistant istemal kar sakta hai',
    'ask the platform to approve the business':
        'platform se business ki ijazat maangein',
    'let this person use the assistant':
        'is bande ko assistant dein',
    'take the assistant away':
        'assistant wapas le lein',
    'make a joining code':
        'dukan jorne ka code banayein',
    'join with a code':
        'code se judein',
    "stop a shop's assistant":
        'kisi dukan ka assistant band karein',
    'allow a shop':
        'dukan ko ijazat dein',
    'tap products, then charge':
        'cheezein dabayein, phir paise lein',
    'open payment':
        'payment kholein',
    'save the sale':
        'sale save karein',
    'nothing paid now':
        'abhi koi paise nahi diye',
    'split the payment':
        'payment ko hisson mein baantein',
    'set this cart aside':
        'yeh cart side par rakhein',
    'carts set aside':
        'side par rakhi carts',
    'bring a held cart back':
        'rakhi hui cart wapas layein',
    'drop a held cart':
        'rakhi hui cart hata dein',
    'drop a cart line':
        'cart se ek cheez hatayein',
    'reprint receipt':
        'raseed dobara print karein',
    'close':
        'band karein',
    'every receipt; click one to open it':
        'har raseed; kholne ke liye us par dabayein',
    'receive money against a balance':
        'baqaya ke paise wasool karein',
    'print it':
        'print karein',
    'goods back':
        'maal wapas',
    'save the return':
        'wapsi save karein',
    'stop':
        'rukein',
    'cancel the sale, stock returns':
        'sale cancel karein, stock wapas aa jayega',
    'later page':
        'agla safha',
    'earlier page':
        'pichhla safha',
    'catalogue, prices, stock':
        'cheezon ki list, qeematein aur stock',
    'new product':
        'naya product',
    'change a product':
        'product tabdeel karein',
    'move to recycle bin':
        'recycle bin mein daalein',
    'save':
        'save karein',
    'previous page':
        'pichhla safha',
    'next page':
        'agla safha',
    'stock counts and recent changes':
        'stock ki ginti aur haal ki tabdeeliyan',
    'correct a count':
        'ginti theek karein',
    'save the change':
        'tabdeeli save karein',
    'product groups':
        'cheezon ke group',
    'new category':
        'nayi category',
    'rename':
        'naam badlein',
    'what you asked suppliers for; stock changes only when received':
        'jo aap ne supplier se mangwaya; stock sirf maal aane par badalta hai',
    'new purchase order':
        'naya purchase order',
    'another product':
        'ek aur cheez',
    'goods arrived':
        'maal aa gaya',
    'save what arrived':
        'jo aaya hai usay save karein',
    'edit an open order':
        'khula order tabdeel karein',
    'stop waiting for it':
        'iska intezar band karein',
    'goods bought from suppliers':
        'supplier se khareeda hua maal',
    'add bought goods to stock':
        'khareeda maal stock mein daalein',
    'its products':
        'iski cheezein',
    'send goods back':
        'maal wapas bhejein',
    'who you buy from':
        'jin se aap khareedte hain',
    'new supplier':
        'naya supplier',
    'change':
        'tabdeel karein',
    'what you owe and payments':
        'aap par kitna baqaya hai aur payments',
    'save money paid':
        'diye hue paise save karein',
    'customers and what they owe':
        'gahak aur un ka udhaar',
    'new customer':
        'naya gahak',
    'udhaar history and payments':
        'udhaar ka hisaab aur payments',
    'save money received':
        'mile hue paise save karein',
    'money spent':
        'kharch hue paise',
    'record spending':
        'kharcha likhein',
    'replace a wrong entry':
        'ghalat entry badlein',
    'cancel with an opposite entry':
        'ulti entry se cancel karein',
    'your shift: starting cash, cash in and out, counting at close':
        'aap ki shift: shuru ke paise, paise aana jana, aakhir mein ginti',
    'start with counted cash':
        'gine hue paison se shuru karein',
    'cash put in, with reason':
        'galle mein dale paise, wajah ke saath',
    'cash removed, with reason':
        'galle se nikale paise, wajah ke saath',
    'count and finish':
        'ginein aur khatam karein',
    'money that came in without a sale':
        'sale ke ilawa aaya hua paisa',
    'record it':
        'usay likhein',
    'totals for a date range':
        'tareekhon ke darmiyan ka total',
    'revenue, cost, profit':
        'sale, lagat, munafa',
    'per day':
        'har din ka',
    'best sellers':
        'sab se zyada bikne wali cheezein',
    'who owes':
        'kis par udhaar hai',
    'spending':
        'kharchay',
    'money in and out, by method':
        'paisa aaya aur gaya, tareeqe ke hisaab se',
    'stock value':
        'stock ki qeemat',
    'your lists':
        'aap ki lists',
    'photos of old ledger books: check each line, then import into udhaar':
        'purani khata kitab ki tasveerein: har line check karein, phir udhaar mein daalein',
    'upload page photos':
        'safhon ki tasveerein daalein',
    'open a page':
        'safha kholein',
    'type another line':
        'ek aur line likhein',
    'keep your changes':
        'apni durustagi save karein',
    'change what customers owe':
        'gahakon ka baqaya tabdeel karein',
    'drop a line':
        'line hata dein',
    'list':
        'list',
    'connect your own WhatsApp Business account and see sent messages':
        'apna WhatsApp Business account jorein aur bheje hue message dekhein',
    'connect':
        'jorein',
    'remove the token':
        'token hata dein',
    'try a failed message again':
        'nakaam message dobara bhejein',
    'restock advice, sales forecast and margins from your records; nothing is ordered':
        'mangwane ka mashwara, sale ka andaza aur margin aap ke apne record se; kuch khud order nahi hota',
    'what to reorder and why':
        'kya aur kyun mangwana hai',
    'expected sales':
        'mutawaqqa sale',
    'low or below-cost products':
        'kam munafa ya lagat se neeche wali cheezein',
    'delivery days, spare stock, low margin':
        'delivery ke din, extra stock, kam margin',
    'earlier forecast against real sales':
        'pichhla andaza aur asal sale',
    'its delivery days':
        'is cheez ke delivery din',
    'shop name, currency, tax, receipt text':
        'dukan ka naam, currency, tax, raseed ki likhai',
    'staff sign-ins and roles':
        'staff ke sign-in aur role',
    'new sign-in':
        'naya sign-in',
    'role, password, switch off':
        'role, password, band karna',
    'save new user':
        'naya user save karein',
    'pair or remove phones':
        'phone jorein ya hatayein',
    'QR code for a phone':
        'phone ke liye QR code',
    'phone loses access':
        'phone ki rasai khatam',
    'refresh':
        'dobara check karein',
    'end the code':
        'code khatam karein',
    'shop name; businesses':
        'dukan ka naam; business',
    'rename the shop':
        'dukan ka naam badlein',
    'backups, restore, move to another computer':
        'backup, wapas lana, doosre computer par le jana',
    'save a copy now':
        'abhi copy save karein',
    'replace data with this copy':
        'data ko is copy se badlein',
    'whole shop in one file':
        'poori dukan ek file mein',
    'load such a file':
        'aisi file load karein',
    'sample data, empty shop only':
        'namoone ka data, sirf khaali dukan mein',
    'export as a spreadsheet':
        'spreadsheet ke taur par nikalein',
    'export':
        'nikalein',
    'your own lists and fields':
        'aap ki apni lists aur khaane',
    'new list':
        'nayi list',
    'get lists suggested from words':
        'bataane par lists ka mashwara lein',
    'ask for a suggestion':
        'mashwara maangein',
    'ask for changes':
        'tabdeeli maangein',
    'approve and make them':
        'manzoor karein aur banayein',
    'another field':
        'ek aur khaana',
    'add to the list':
        'list mein daalein',
    'archive field':
        'khaana archive karein',
    'archive the list':
        'list archive karein',
    'see records':
        'record dekhein',
    'archived records':
        'archive kiye hue record',
    'bring back':
        'wapas layein',
    'who changed what':
        'kis ne kya badla',
    'other POS databases (not usable in the desktop app yet)':
        'doosre POS database (desktop app mein abhi kaam nahi karta)',
    'add':
        'daalein',
    'check':
        'check karein',
    'its tables':
        'iske tables',
    'list tables':
        'tables ki list',
    'view':
        'dekhein',
    'allow a table':
        'table ki ijazat dein',
    'disallow':
        'ijazat khatam',
    'Pay a supplier':
        'Supplier ko paise dein',
    'Search the supplier.':
        'Supplier dhoondein.',
    'Press Ledger.':
        'Ledger dabayein.',
    'Type the amount.':
        'Raqam likhein.',
    'Press Pay supplier.':
        'Pay supplier dabayein.',
    'Return goods to a supplier':
        'Supplier ko maal wapas karein',
    'Open the purchase.':
        'Khareedari kholein.',
    'Type how many are going back.':
        'Likhein kitne wapas ja rahe hain.',
    'Press Return to supplier.':
        'Return to supplier dabayein.',
    'Cancel a purchase order':
        'Purchase order cancel karein',
    'Press Cancel order beside it and confirm.':
        'Us ke saath Cancel order dabayein aur confirm karein.',
    'Put cash in or take it out of the drawer':
        'Galle mein paise daalein ya nikalein',
    'Type why.':
        'Wajah likhein.',
    'Press Take cash out, or Add cash.':
        'Take cash out ya Add cash dabayein.',
    'Close your shift':
        'Apni shift band karein',
    'Count the drawer and type the amount.':
        'Galla ginein aur raqam likhein.',
    'Press Close shift and confirm.':
        'Close shift dabayein aur confirm karein.',
    'Open your shift':
        'Apni shift kholein',
    'Press Open shift.':
        'Open shift dabayein.',
    'Reverse other income':
        'Doosri aamdani ulti karein',
    'Press Reverse beside the entry and confirm.':
        'Entry ke saath Reverse dabayein aur confirm karein.',
    'Record other income':
        'Doosri aamdani likhein',
    'Press + Add income.':
        '+ Add income dabayein.',
    'Type where it came from.':
        'Likhein paisa kahan se aaya.',
    'Press Save.':
        'Save dabayein.',
    'Choose accepted payment methods':
        'Payment ke tareeqe chunein',
    'Tick the methods the shop accepts.':
        'Jo tareeqe dukan leti hai un par tick lagayein.',
    "Set a customer's credit limit":
        'Gahak ki udhaar had muqarrar karein',
    'Search the customer.':
        'Gahak dhoondein.',
    'Press Edit.':
        'Edit dabayein.',
    'Type the Credit limit (0 means none).':
        'Credit limit likhein (0 ka matlab koi had nahi).',
    'Give or remove the assistant':
        'Assistant dein ya hatayein',
    'In People in this shop, press Give (or Remove) beside the person.':
        'People in this shop mein bande ke saath Give (ya Remove) dabayein.',
    'Add a shop to the business':
        'Business mein ek dukan jorein',
    'Main shop: press Add another shop to get a code.':
        'Bari dukan: code lene ke liye Add another shop dabayein.',
    "On the other shop's computer open Home, Assistant access, type the code, press Join business.":
        'Doosri dukan ke computer par Home, Assistant access kholein, code likhein aur Join business dabayein.',
    'To stop a shop, press its On · switch off button.':
        'Dukan band karne ke liye us ka On · switch off button dabayein.',
    'Ask for assistant approval':
        'Assistant ki ijazat maangein',
    'Press Request access, then wait for approval.':
        'Request access dabayein, phir manzoori ka intezar karein.',
    'Change a password':
        'Password badlein',
    'Press Edit beside the person.':
        'Bande ke saath Edit dabayein.',
    'Type the new password.':
        'Naya password likhein.',
    'Switch off or change a staff sign-in':
        'Staff ka sign-in band ya tabdeel karein',
    'Choose the role, or untick Can sign in to switch them off.':
        'Role chunein, ya band karne ke liye Can sign in ka tick hatayein.',
    'Add a staff sign-in':
        'Staff ka sign-in banayein',
    'Press + Add user.':
        '+ Add user dabayein.',
    'Type a username.':
        'Username likhein.',
    'Choose the role.':
        'Role chunein.',
    'Type a password of 8 or more characters.':
        '8 ya zyada haroof ka password likhein.',
    'Press Create.':
        'Create dabayein.',
    'Pair a phone':
        'Phone jorein',
    'Choose who the phone acts as.':
        'Chunein ke phone kis ke naam par chalega.',
    'Press Show pairing code.':
        'Show pairing code dabayein.',
    'In the phone app press Scan the code on the computer. The code works once, for 3 minutes.':
        'Phone app mein Scan the code on the computer dabayein. Code ek baar, 3 minute ke liye chalta hai.',
    'Remove a phone':
        'Phone hatayein',
    'Press Remove beside the phone, then confirm.':
        'Phone ke saath Remove dabayein, phir confirm karein.',
    'Restore a backup':
        'Backup wapas layein',
    "Press Restore beside the copy you want and confirm. Today's data is saved first. Then restart the app.":
        'Jo copy chahiye us ke saath Restore dabayein aur confirm karein. Aaj ka data pehle save hota hai. Phir app dobara chalayein.',
    'Erase data':
        'Data mitayein',
    'The app has no erase button. Make a backup before any big change.':
        'App mein mitane ka button nahi. Koi bari tabdeeli karne se pehle backup banayein.',
    'Export records to a spreadsheet':
        'Record spreadsheet mein nikalein',
    'Under Export records press the kind you want; the file is saved on this computer.':
        'Export records mein jo chahiye us par dabayein; file isi computer par save hoti hai.',
    'Take a backup':
        'Backup lein',
    'Press Create backup now. Use download beside it to keep a copy elsewhere.':
        'Create backup now dabayein. Copy kahin aur rakhne ke liye us ke saath download dabayein.',
    'Move the shop to another computer':
        'Dukan doosre computer par le jayein',
    'Press Download package, copy the file to the new computer.':
        'Download package dabayein aur file naye computer par copy karein.',
    'On the new computer press Restore package and choose the file.':
        'Naye computer par Restore package dabayein aur file chunein.',
    'Load demo data':
        'Namoone ka data load karein',
    'Press Load demo data (shown only in an empty shop).':
        'Load demo data dabayein (sirf khaali dukan mein nazar aata hai).',
    'Cancel (void) a sale':
        'Sale cancel (void) karein',
    'Find the receipt.':
        'Raseed dhoondein.',
    'Click the sale.':
        'Sale par dabayein.',
    'Press Void sale and confirm. Stock goes back.':
        'Void sale dabayein aur confirm karein. Stock wapas aa jata hai.',
    'Return goods or refund':
        'Maal wapsi ya paise wapas',
    'Press Return items.':
        'Return items dabayein.',
    'Type how many came back.':
        'Likhein kitne wapas aaye.',
    'Press Record return and confirm.':
        'Record return dabayein aur confirm karein.',
    'Correct or reverse an expense':
        'Kharcha theek ya ulta karein',
    'Press Correct to replace it, or Reverse to cancel it.':
        'Badalne ke liye Correct, ya cancel karne ke liye Reverse dabayein.',
    'Press Save (or confirm).':
        'Save dabayein (ya confirm karein).',
    'Remove a product':
        'Product hatayein',
    'Press Edit beside the product.':
        'Product ke saath Edit dabayein.',
    'Press Archive and confirm. It can be restored from Recycle bin.':
        'Archive dabayein aur confirm karein. Recycle bin se wapas aa sakta hai.',
    'Remove a customer or supplier':
        'Gahak ya supplier hatayein',
    'Press Edit beside the person (suppliers are under Stock, Suppliers).':
        'Bande ke saath Edit dabayein (supplier Stock, Suppliers mein hain).',
    'Press Archive and confirm.':
        'Archive dabayein aur confirm karein.',
    'Bring back an archived record':
        'Archive kiya record wapas layein',
    'Press Restore beside the record.':
        'Record ke saath Restore dabayein.',
    'Archive a list or field':
        'List ya khaana archive karein',
    'Open the list in Lists.':
        'Lists mein woh list kholein.',
    'Use Archive beside a field, or Archive list.':
        'Khaane ke saath Archive dabayein, ya Archive list.',
    'Change shop name, currency, tax or receipt text':
        'Dukan ka naam, currency, tax ya raseed ki likhai badlein',
    'Edit the field (shop name, currency, tax, receipt text).':
        'Khaana tabdeel karein (dukan ka naam, currency, tax, raseed ki likhai).',
    'Press Save settings.':
        'Save settings dabayein.',
    'Hold a sale and resume it':
        'Sale side par rakhein aur wapas layein',
    'With products in the cart, press Hold sale.':
        'Cart mein cheezein hon to Hold sale dabayein.',
    'To bring it back, press Held sales, then Resume.':
        'Wapas lane ke liye Held sales dabayein, phir Resume.',
    'Take payment in two ways':
        'Do tareeqon se payment lein',
    'Press Charge.':
        'Charge dabayein.',
    'Press + Another method and enter each amount.':
        '+ Another method dabayein aur har raqam likhein.',
    'Press Complete sale.':
        'Complete sale dabayein.',
    'See money in and out':
        'Paisa aana jana dekhein',
    'Choose the dates.':
        'Tareekhein chunein.',
    'Press Cash flow.':
        'Cash flow dabayein.',
    'Receive an order':
        'Order wasool karein',
    'Press Receive beside the order.':
        'Order ke saath Receive dabayein.',
    'Enter what arrived and the invoice prices.':
        'Jo aaya aur bill ki qeematein likhein.',
    'Press Add to stock.':
        'Add to stock dabayein.',
    'Make a purchase order':
        'Purchase order banayein',
    'Press + New order.':
        '+ New order dabayein.',
    'Choose the supplier, then products and quantities.':
        'Supplier chunein, phir cheezein aur ginti.',
    'Press Save order.':
        'Save order dabayein.',
    'See what to reorder':
        'Dekhein kya mangwana hai',
    'Press Restock; each line shows why that quantity is suggested.':
        'Restock dabayein; har line batati hai itna kyun mangwana hai.',
    'See expected sales':
        'Mutawaqqa sale dekhein',
    'Press Forecast.':
        'Forecast dabayein.',
    'Find low or below-cost margins':
        'Kam ya lagat se neeche margin dhoondein',
    'Press Margins and choose the dates.':
        'Margins dabayein aur tareekhein chunein.',
    'Describe your records and get lists suggested':
        'Apni zaroorat bata kar lists ka mashwara lein',
    'Press Describe it to the assistant.':
        'Describe it to the assistant dabayein.',
    'Say what you want to keep.':
        'Batayein aap kya record rakhna chahte hain.',
    'Press Suggest lists, check it, then press Create these lists.':
        'Suggest lists dabayein, check karein, phir Create these lists dabayein.',
    'Import an old paper ledger':
        'Purana khata daalein',
    'Add a clear photo of a page.':
        'Safhe ki saaf tasveer daalein.',
    'Press Check, correct every line against the picture.':
        'Check dabayein aur har line tasveer se mila kar theek karein.',
    'Tick the lines you checked and press Import ticked entries.':
        'Check ki hui lines par tick lagayein aur Import ticked entries dabayein.',
    'Set up WhatsApp':
        'WhatsApp lagayein',
    'Follow the three steps, then paste the Phone number ID and token.':
        'Teen qadam poore karein, phir Phone number ID aur token daalein.',
    'Press Save WhatsApp setup.':
        'Save WhatsApp setup dabayein.',
    'Send on WhatsApp':
        'WhatsApp par bhejein',
    "Open the customer's Ledger.":
        'Gahak ka Ledger kholein.',
    'Press it, check the number, then Send message.':
        'Button dabayein, number check karein, phir Send message dabayein.',
    'Finish setting up the shop':
        'Dukan ka setup mukammal karein',
    'Setup opens from Home until it is finished. Press Help at the top of any screen for its tips.':
        'Setup poora hone tak Home se khulta hai. Kisi bhi screen ke tips ke liye upar Help dabayein.',
    'Add a category':
        'Category daalein',
    'Press + Add.':
        '+ Add dabayein.',
    'Type the name.':
        'Naam likhein.',
    'Give udhaar (credit sale)':
        'Udhaar par sale karein',
    'Tap the products.':
        'Cheezein dabayein.',
    'Choose the customer (needed for udhaar).':
        'Gahak chunein (udhaar ke liye zaroori hai).',
    'Press All on udhaar, or type the part paid and tick add the balance to udhaar.':
        'All on udhaar dabayein, ya jitne paise mile likhein aur baqi udhaar mein daalne par tick karein.',
    'Give a discount':
        'Riayat dein',
    'Type the discount on the whole sale; for one product use Off this line under it.':
        'Poori sale ki riayat likhein; ek cheez ke liye us ke neeche Off this line istemal karein.',
    'Receive udhaar money':
        'Udhaar ke paise wasool karein',
    'Press Receive payment.':
        'Receive payment dabayein.',
    'See who owes money':
        'Dekhein kis par udhaar hai',
    'Press Outstanding.':
        'Outstanding dabayein.',
    'Print or reprint a receipt':
        'Raseed print karein',
    'Press Print receipt.':
        'Print receipt dabayein.',
    'Make a sale':
        'Sale karein',
    'Search or scan the product.':
        'Cheez dhoondein ya scan karein.',
    'Tap it; change the quantity in the cart.':
        'Us par dabayein; cart mein ginti badlein.',
    'Check the amount paid and press Complete sale.':
        'Diye hue paise check karein aur Complete sale dabayein.',
    'Add a product':
        'Product daalein',
    'Fill name, cost price, sale price and opening stock.':
        'Naam, khareed qeemat, farokht qeemat aur shuru ka stock likhein.',
    'Change a price':
        'Qeemat badlein',
    'Search the product.':
        'Product dhoondein.',
    'Change Sale price.':
        'Sale price badlein.',
    'Correct stock':
        'Stock theek karein',
    'Press + Adjust stock.':
        '+ Adjust stock dabayein.',
    'Choose the product.':
        'Product chunein.',
    'Type + to add or - to remove, and a reason.':
        'Daalne ke liye + ya nikalne ke liye -, aur wajah likhein.',
    'Press Apply.':
        'Apply dabayein.',
    'Record a purchase':
        'Khareedari likhein',
    'Press + Record purchase.':
        '+ Record purchase dabayein.',
    'Choose product and supplier, enter quantity and unit cost.':
        'Product aur supplier chunein, ginti aur unit cost likhein.',
    'Add an expense':
        'Kharcha likhein',
    'Press + Add expense.':
        '+ Add expense dabayein.',
    'Type the category.':
        'Category likhein.',
    'Add a customer':
        'Gahak daalein',
    'Type name and phone.':
        'Naam aur phone number likhein.',
    'Add a supplier':
        'Supplier daalein',
    'See profit and sales totals':
        'Munafa aur sale ke total dekhein',
    'Press Summary.':
        'Summary dabayein.',
    'Create your own list':
        'Apni list banayein',
    'Press + Create a list.':
        '+ Create a list dabayein.',
    'Name it and add fields.':
        'List ka naam dein aur khaane daalein.',
    'Press Create list.':
        'Create list dabayein.',
    'Choose how the assistant listens and speaks':
        'Chunein assistant kaise sune aur bole',
    'Press Voice and choose for listening and for speaking.':
        'Voice dabayein aur sunne aur bolne ka tareeqa chunein.',
    'tips for this screen':
        'is screen ke tips',
    'point at each thing on this screen':
        'is screen ki har cheez dikhayein',
    'close the tip':
        'tip band karein',
    'leave setup for now':
        'setup abhi chhor dein',
    'save this setup step':
        'setup ka yeh qadam save karein',
    'no extra lists':
        'koi extra list nahi',
    'open Lists':
        'Lists kholein',
    'message the receipt':
        'raseed message karein',
    'remind them':
        'unhein yaad dilayein',
    'send their account':
        'un ka hisaab bhejein',
    'send the order to the supplier':
        'supplier ko order bhejein',
    'send it now':
        'abhi bhejein',
    'setup is complete':
        'setup mukammal hai',
    'talk to the assistant':
        'assistant se baat karein',
    'open or close the assistant':
        'assistant kholein ya band karein',
    'load again':
        'dobara load karein',
    'paid in full':
        'poori adaigi ho gayi',
    'partly paid; the rest is udhaar':
        'thori adaigi; baqi udhaar hai',
    'cancelled; stock went back':
        'cancel; stock wapas gaya',
    'goods that came back':
        'wapas aaya hua maal',
    'stock above minimum':
        'stock had se upar hai',
    'at or below minimum: reorder':
        'had par ya neeche: dobara mangwayein',
    'cancelled by an opposite entry':
        'ulti entry se cancel',
    'no longer has access':
        'ab rasai nahi',
    'assistant not approved or not given to you':
        'assistant manzoor nahi ya aap ko nahi diya',
    'asked, not decided':
        'manga gaya, faisla baqi',
    'online service unreachable; selling works':
        'online service tak rasai nahi; sale chalti rahegi',
    'owns the shop':
        'dukan ka malik',
    'first account of the shop; also adds other owners':
        'dukan ka pehla account; doosre malik bhi shamil karta hai',
    'change your own password or recovery code':
        'apna password ya recovery code badlein',
    'save the new password':
        'naya password save karein',
    'make a new recovery code; the old one stops working':
        'naya recovery code banayein; purana band ho jayega',
    'the recovery code is written down':
        'recovery code likh liya',
    'set a new password using the recovery code':
        'recovery code se naya password lagayein',
    'return to sign in':
        'wapas sign in par jayein',
    'Change your own password':
        'Apna password badlein',
    'Press My password at the bottom of the menu.':
        'Menu ke neeche My password dabayein.',
    'Type your current password.':
        'Apna maujooda password likhein.',
    'Press Change password.':
        'Change password dabayein.',
    'send this picture to the paid reader for drafts':
        'yeh tasveer drafts ke liye paid reader ko bhejein',
    'Read online sends the picture to the paid reader if you want drafts.':
        'Drafts chahiye to Read online tasveer paid reader ko bhejta hai.',
    'see your figures on the website':
        'apne hisab website par dekhein',
    'copy your private link':
        'apna private link copy karein',
    'older links stop working':
        'purane links band ho jayenge',
    'stop all links':
        'tamam links band karein',
    'See my shop on the web':
        'Apni dukan web par dekhein',
    'Press Turn on web dashboard.':
        'Turn on web dashboard dabayein.',
    'Open the link or scan the code on your phone. Keep it private.':
        'Phone par link kholein ya code scan karein. Ise private rakhein.',
    'return, then sell what they take instead':
        'wapsi lein, phir jo woh le jayein woh bechein',
    'Exchange goods':
        'Maal tabdeel karna',
    'Open the sale.':
        'Sale kholein.',
    'Press Return items and enter what came back.':
        'Return items dabayein aur jo wapas aaya likhein.',
    'Press Return and exchange, then sell what they take instead.':
        'Return and exchange dabayein, phir jo woh le jayein bechein.',
    'This is the first page. It shows today at a glance: how much you sold, what is running out and, for the owner, profit, cash in the drawers and money owed.':
        'Yeh pehla safha hai. Aaj ka haal ek nazar mein: kitni sale hui, kaunsa maal khatam ho raha hai, aur malik ke liye munafa, galle ka paisa aur udhaar.',
    'Here you talk to your helper. Type or speak what you want in your own words. It answers questions, opens pages and prepares work, and it changes nothing until you press Confirm.':
        'Yahan aap apne madadgar se baat karte hain. Apne alfaz mein likhein ya bolein. Woh jawab deta hai, safhe kholta hai aur kaam tayyar karta hai, aur Confirm dabaye baghair kuch nahi badalta.',
    'This page decides who may use the helper. The owner first asks for approval, then gives it to staff one by one. A second shop can also be joined here.':
        'Yeh safha tay karta hai ke madadgar kaun istemal kare. Pehle malik ijazat mangta hai, phir har mulazim ko alag deta hai. Doosri dukan bhi yahin se jurti hai.',
    'This is where you sell. Tap the things the customer is buying, press Charge, enter the money received, and the sale is saved. Stock goes down by itself.':
        'Yahan aap bechte hain. Gahak ki cheezein dabayein, Charge dabayein, mili hui raqam likhein, aur sale save ho jati hai. Stock khud kam ho jata hai.',
    'Every bill you made is kept here. Open one to print it again, take goods back, receive the rest of the money, or cancel a wrong sale.':
        'Aap ka har bill yahan rakha hai. Koi bill kholein to dobara print karein, maal wapas lein, baqi paise lein, ya ghalat sale cancel karein.',
    'The list of everything you sell, with its price, cost and how many are left. Add new things here and change prices here.':
        'Har bikne wali cheez ki list: qeemat, lagat aur kitni bachi hai. Nayi cheez yahan daalein aur qeemat yahan badlein.',
    'Use this when the shelf and the computer do not match, for example after counting, damage or loss. Write how many to add or remove, and why.':
        'Jab shelf aur computer ka hisab na mile, jaise ginti, kharabi ya gumshudgi ke baad, to yeh istemal karein. Likhein kitne barhane ya ghatane hain, aur kyun.',
    'Groups such as Drinks or Biscuits, so that products are easier to find.':
        'Groups jaise Drinks ya Biscuit, taake cheezein asani se milein.',
    'A list of what you have asked a supplier to send. Nothing is added to stock until you press Receive when the goods arrive.':
        'Supplier se jo maal manga hai us ki list. Jab tak maal aane par Receive na dabayein, stock mein kuch nahi barhta.',
    'Goods you have bought. Saving a purchase adds them to stock, and whatever you did not pay is written as money you owe the supplier.':
        'Aap ka khareeda hua maal. Khareedari save karne se stock barhta hai, aur jo paise nahi diye woh supplier ka udhaar likha jata hai.',
    'The people you buy from. Their Ledger shows how much you owe each one and lets you record money you paid.':
        'Jin se aap maal lete hain. Un ke Ledger mein dikhta hai kis ko kitna dena hai, aur diye hue paise wahin likhte hain.',
    'Your regular customers and their udhaar. Open Ledger to see what someone owes and to record money they pay.':
        'Aap ke pakke gahak aur un ka udhaar. Ledger kholein to dikhta hai kis ne kitna dena hai, aur mile hue paise likhte hain.',
    'Money spent to run the shop, like rent, electricity or tea. These are taken out when profit is worked out. A wrong entry is corrected, never rubbed out.':
        'Dukan chalane ka kharcha, jaise kiraya, bijli ya chai. Munafa nikalte waqt yeh ghataye jate hain. Ghalat entry theek ki jati hai, mitai nahi jati.',
    'Your cash box for the day. Count the money when you start, note any cash you put in or take out, and count again when you finish. The app shows if money is short or extra.':
        'Aap ka din ka galla. Shuru mein paise ginein, beech mein daale ya nikale hue paise likhein, aur aakhir mein dobara ginein. App batati hai paise kam hain ya zyada.',
    'Money that came in without selling anything, like rent from a shelf or a commission.':
        'Bina kuch beche aaya hua paisa, jaise shelf ka kiraya ya commission.',
    'Totals for any dates you choose: sales, profit, best selling things, who owes you, spending, and money in and out.':
        'Apni chuni hui tareekhon ka hisab: sale, munafa, sab se zyada bikne wala maal, kis ne dena hai, kharcha, aur paisa aana jana.',
    'Moves your old udhaar notebook into the app. Take a photo of a page, check every line yourself, then import it. Read online can draft the lines for a fee; you must still check them.':
        'Purana udhaar ka register app mein laata hai. Safhe ki tasveer lein, har line khud check karein, phir import karein. Read online paise le kar lines likh deta hai; check phir bhi aap ne karna hai.',
    "Connect your shop's own WhatsApp Business account to send bills, reminders and orders. Meta charges your account for messages. Nothing is sent unless you press send.":
        'Dukan ka apna WhatsApp Business account jorein taake bill, yaad dahani aur order bhej sakein. Paigham ke paise Meta aap ke account se leta hai. Send dabaye baghair kuch nahi jata.',
    'Advice worked out from your own records: what to buy again, what may sell in the coming days, and which things earn too little. It only suggests; it orders nothing.':
        'Aap ke apne record se mashwara: kya dobara mangwana hai, aane wale dinon mein kya bik sakta hai, aur kis cheez par munafa kam hai. Yeh sirf mashwara deta hai, order nahi karta.',
    "The shop's name, currency, tax, the words printed on the receipt, and which ways of payment you accept.":
        'Dukan ka naam, currency, tax, receipt par chapne wale alfaz, aur kaunse tareeqon se paise lete hain.',
    'Give each worker their own sign-in. The Business Owner can add Shop Owners, Managers and Cashiers. A Shop Owner can add Managers and Cashiers. Cashiers see and do the least.':
        'Har mulazim ko apna sign in dein. Business Owner doosre Shop Owner, Manager aur Cashier bana sakta hai. Shop Owner sirf Manager aur Cashier. Cashier sab se kam dekhta aur karta hai.',
    'Connect an Android phone to the shop. Show the code here and scan it with the phone. Remove a phone at once if it is lost.':
        'Android phone ko dukan se jorein. Yahan code dikhayein aur phone se scan karein. Phone gum ho to foran Remove karein.',
    "The shop's name and the web dashboard. The dashboard gives you a private link that shows today's figures on your phone from anywhere, while the shop computer is on and online.":
        'Dukan ka naam aur web dashboard. Dashboard ek private link deta hai jis se aap kahin se bhi phone par aaj ka hisab dekhte hain, jab dukan ka computer on aur online ho.',
    'Safe copies of all your shop data. Make a backup and keep one on a USB or another place. This page also moves the shop to a new computer and exports records to a spreadsheet.':
        'Dukan ke poore data ki mehfooz copy. Backup banayein aur ek copy USB ya doosri jagah rakhein. Yahin se dukan naye computer par jati hai aur record spreadsheet mein nikalte hain.',
    'Make your own lists for anything else you need to note, such as repairs or deliveries, with the columns you choose.':
        'Apni zaroorat ki list banayein, jaise repair ya delivery, apne chune hue khanon ke saath.',
    'Things you removed wait here. Restore brings one back.':
        'Jo cheezein aap ne hatayi hain woh yahan hoti hain. Restore se wapas aati hain.',
    'A diary of who changed what and when. It cannot be edited.':
        'Kis ne kya aur kab badla, is ki diary. Is mein tabdeeli nahi ho sakti.',
    "Meant for reading another sales system's database. It does not work in the desktop app yet.":
        'Kisi doosre sales system ka data parhne ke liye. Desktop app mein abhi kaam nahi karta.',
    'Udhaar means the customer takes goods now and pays later. Choose the customer, then charge; what is not paid is added to what they owe.':
        'Udhaar ka matlab hai gahak maal abhi le aur paise baad mein de. Gahak chunein, phir charge karein; jo paise nahi mile woh us ke zimme likhe jate hain.',
    'A credit limit is the most udhaar one customer may owe. 0 means no limit. A manager or an owner sets it.':
        'Credit limit woh zyada se zyada udhaar hai jo ek gahak par ho sakta hai. 0 ka matlab koi limit nahi. Isay manager ya malik rakhta hai.',
    "A discount is money taken off the price. A manager or an owner can give it on a sale. A customer may also have their own discount, which any cashier's sale applies by itself.":
        'Discount qeemat mein se kam ki gayi raqam hai. Manager ya malik sale par de sakta hai. Kisi gahak ka apna discount bhi ho sakta hai jo cashier ki sale par bhi khud lagta hai.',
    'A shift is your turn at the cash box. You open it by counting the starting cash and close it by counting again. The app compares your count with what should be there.':
        'Shift galle par aap ki baari hai. Shuru mein paise gin kar kholte hain aur aakhir mein dobara gin kar band karte hain. App aap ki ginti ko asal hisab se milati hai.',
    'Cost price is what you paid for one piece. Profit is worked out from it, so keep it correct.':
        'Cost price woh hai jo aap ne ek cheez ke liye diya. Munafa isi se nikalta hai, is liye sahi rakhein.',
    'Sale price is what the customer pays for one piece, before tax.':
        'Sale price woh hai jo gahak ek cheez ka deta hai, tax se pehle.',
    'Low stock alert is the number at which the app warns you to buy more.':
        'Low stock alert woh ginti hai jis par app aap ko maal mangwane ki yaad dilati hai.',
    'A barcode is the printed lines on a packet. Scan it on New sale and the product is found. SKU is your own short code for a product.':
        'Barcode packet par chapi lakeerein hain. New sale par scan karein to cheez mil jati hai. SKU cheez ka aap ka apna chhota code hai.',
    'Void cancels a whole wrong sale. The goods go back into stock and the money is recorded as given back. Only a manager or an owner can do it, and it cannot be undone.':
        'Void poori ghalat sale cancel karta hai. Maal stock mein wapas aata hai aur paise wapas diye hue likhe jate hain. Sirf manager ya malik kar sakta hai, aur yeh wapas nahi hota.',
    'A return takes back some or all goods of a sale. Udhaar is reduced first and the rest is given back as money. Mark damaged goods so they do not return to stock.':
        'Return mein sale ka kuch ya poora maal wapas lete hain. Pehle udhaar kam hota hai aur baqi paise wapas hote hain. Kharab maal par nishan lagayein taake woh stock mein na aaye.',
    'An exchange means the customer brings something back and takes something else. Record the return with Return and exchange, then make a new sale.':
        'Exchange ka matlab gahak ek cheez wapas de aur doosri le jaye. Return and exchange se wapsi likhein, phir nayi sale banayein.',
    'Hold sale keeps a half done bill aside so you can serve the next person. Bring it back from Held sales.':
        'Hold sale adhoora bill side par rakhta hai taake agle gahak ko dekh sakein. Held sales se wapas layein.',
    'A purchase order is a note of what you asked a supplier for. It changes no stock until the goods are received.':
        'Purchase order likha hua hai ke supplier se kya manga. Maal milne tak stock nahi badalta.',
    'Margin is how much you earn on a product: the selling price minus the cost, as a share of the price.':
        'Margin cheez par aap ki kamai hai: bechne ki qeemat mein se lagat nikal kar, qeemat ke hisab se.',
    'A forecast is a careful guess of future sales, made from your past sales. It can be wrong, especially with little history.':
        'Forecast aap ki purani sale se aane wali sale ka andaza hai. Yeh ghalat bhi ho sakta hai, khaas kar jab record kam ho.',
    'A backup is a saved copy of your shop data. If the computer breaks, a copy kept elsewhere brings your shop back.':
        'Backup dukan ke data ki save ki hui copy hai. Computer kharab ho to doosri jagah rakhi copy se dukan wapas aa jati hai.',
    "Restore replaces today's data with an older copy. Today's data is saved first.":
        'Restore aaj ke data ki jagah purani copy lata hai. Pehle aaj ka data save hota hai.',
    'Archive removes something from your lists without destroying it. It can be brought back from the Recycle bin.':
        'Archive cheez ko list se hata deta hai magar mitata nahi. Recycle bin se wapas la sakte hain.',
    'The recovery code is a spare key for the Business Owner. If you forget your password, press Forgot password on the sign-in page and enter it. Make a new one under My password. Staff ask an owner for a new password.':
        'Recovery code Business Owner ki spare chabi hai. Password bhool jayein to sign in safhe par Forgot password dabayein aur yeh likhein. Naya code My password se banta hai. Mulazim malik se naya password lein.',
    'The Business Owner is the first account and can do everything, including adding other owners. A Shop Owner runs the shop and adds staff. A Manager handles stock, returns and reports. A Cashier sells.':
        'Business Owner pehla account hai aur sab kuch kar sakta hai, doosre malik bhi bana sakta hai. Shop Owner dukan chalata hai aur mulazim banata hai. Manager stock, wapsi aur report dekhta hai. Cashier bechta hai.',
    "The web dashboard shows your shop's figures on another phone or computer through a private link. Turn it on under Manage, Business. Anyone with the link can see them, so make a New link if it leaks.":
        'Web dashboard private link se doosre phone ya computer par dukan ka hisab dikhata hai. Manage, Business se on karein. Jis ke paas link ho woh dekh sakta hai, is liye link bahar jaye to New link banayein.',
    "Selling, stock, udhaar, reports and backups work without internet. The helper's harder questions, online reading, WhatsApp, the web dashboard and phones away from the shop need internet.":
        'Sale, stock, udhaar, report aur backup internet ke baghair chalte hain. Madadgar ke mushkil sawal, online parhna, WhatsApp, web dashboard aur dukan se door phone ke liye internet chahiye.',
    'The assistant is your helper inside the app. It answers about your shop, shows which button to press, and prepares work that you confirm. It never deletes or changes money settings by itself.':
        'Assistant app ke andar aap ka madadgar hai. Dukan ke sawalon ka jawab deta hai, button dikhata hai, aur kaam tayyar karta hai jise aap confirm karte hain. Khud kuch mitata ya paise ki setting nahi badalta.',
    'This lowers what you owe that supplier.':
        'Is se us supplier ka aap par udhaar kam hota hai.',
    'The goods leave your stock and what you owe the supplier is adjusted.':
        'Maal stock se nikalta hai aur supplier ka hisab theek hota hai.',
    'You stop waiting for these goods. Stock does not change.':
        'Aap is maal ka intezar khatam karte hain. Stock nahi badalta.',
    'This keeps your drawer count right.':
        'Is se galle ka hisab sahi rehta hai.',
    'The app tells you if cash is short or extra.':
        'App batati hai paise kam hain ya zyada.',
    "The amount you type is where today's cash count starts.":
        'Jo raqam likhenge wahin se aaj ka galla shuru hota hai.',
    'The wrong entry stays visible with an opposite one beside it.':
        'Ghalat entry dikhti rehti hai aur us ke saath ulti entry lagti hai.',
    'It is added to profit and cash, not to sales.':
        'Yeh munafe aur galle mein jurta hai, sale mein nahi.',
    'Only the ticked ways are offered when taking money.':
        'Paise lete waqt sirf nishan wale tareeqe dikhte hain.',
    'A sale that goes past this needs a manager or an owner.':
        'Is se zyada udhaar wali sale ke liye manager ya malik chahiye.',
    'The person can then use, or no longer use, the assistant.':
        'Us ke baad woh shakhs assistant istemal kar sakta hai, ya nahi.',
    'Both shops then share one approval for the assistant. Each keeps its own records.':
        'Dono dukanon ki assistant ijazat ek ho jati hai. Record har ek ka alag rehta hai.',
    'Approval is given online; until then typed commands the app understands still work.':
        'Ijazat online milti hai; tab tak app ke samajhne wale likhe hue kaam chalte hain.',
    'You only see figures there; nothing can be changed from the web.':
        'Wahan sirf hisab dikhta hai; web se kuch badla nahi ja sakta.',
    'The return and the new sale are two separate bills.':
        'Wapsi aur nayi sale do alag bill hote hain.',
    'You stay signed in here; other devices using your sign-in are signed out.':
        'Aap yahan sign in rehte hain; aap ke sign in wale doosre device bahar ho jate hain.',
    'Give the person the new password privately.':
        'Naya password us shakhs ko akele mein dein.',
    'A switched off account cannot sign in; its old records stay.':
        'Band account sign in nahi kar sakta; us ka purana record rehta hai.',
    'The person signs in with this name and password.':
        'Woh shakhs isi naam aur password se sign in karta hai.',
    'The phone then works as the person you chose, with only their permissions.':
        'Phone us shakhs ke tor par chalta hai jise chuna, sirf us ki ijazat ke saath.',
    'That phone stops working with your shop at once.':
        'Woh phone foran dukan se kat jata hai.',
    'Sales made after that copy will not be in it.':
        'Us copy ke baad ki sale us mein nahi hogi.',
    'Removed items can be brought back; a full wipe is not offered.':
        'Hatayi cheezein wapas aa sakti hain; poora data mitane ka button nahi hai.',
    'The file opens in Excel or similar. It does not replace a backup.':
        'File Excel jaisi app mein khulti hai. Yeh backup ki jagah nahi.',
    'Keep a copy away from this computer, for example on a USB.':
        'Ek copy is computer se alag rakhein, jaise USB mein.',
    'Do the last sale before making the package, so nothing is missed.':
        'Package banane se pehle aakhri sale kar lein taake kuch reh na jaye.',
    'These are practice records, only for an empty shop.':
        'Yeh mashq ka record hai, sirf khali dukan ke liye.',
    'Stock goes back and the money is recorded as returned. It cannot be undone.':
        'Stock wapas aata hai aur paise wapas diye likhe jate hain. Yeh wapas nahi hota.',
    'Udhaar is reduced first; the rest is money back to the customer.':
        'Pehle udhaar kam hota hai; baqi paise gahak ko wapas.',
    'The money is returned but the goods are not added back to stock.':
        'Paise wapas hote hain magar maal stock mein nahi jurta.',
    'The old entry stays visible, so the history is honest.':
        'Purani entry dikhti rehti hai taake hisab saaf rahe.',
    "Old bills keep the product's name.":
        'Purane bill mein cheez ka naam rehta hai.',
    'Their old bills and balance history stay.':
        'Un ke purane bill aur hisab rehte hain.',
    'It returns to its list as it was.':
        'Woh apni list mein pehle jaisi wapas aati hai.',
    'Archived lists are cleared after some days, so restore soon if it was a mistake.':
        'Archive list kuch dinon baad saaf ho jati hai, ghalti ho to jaldi wapas layein.',
    'The new values show on new receipts.':
        'Naye receipt par nayi cheezein nazar aati hain.',
    'A held sale takes no stock until it is completed.':
        'Held sale poori hone tak stock kam nahi karti.',
    'The amounts together must cover the bill, or the rest goes to udhaar.':
        'Dono raqam mil kar bill poora karein, warna baqi udhaar mein jata hai.',
    'This is money that moved, which can differ from sales when udhaar is used.':
        'Yeh asal mein aaya gaya paisa hai; udhaar ki wajah se sale se alag ho sakta hai.',
    'Now the goods are added to stock and the amount to what you owe.':
        'Ab maal stock mein aur raqam aap ke udhaar mein jurti hai.',
    'Nothing is bought or sent by itself; it is your note of the order.':
        'Khud kuch khareeda ya bheja nahi jata; yeh aap ke order ka note hai.',
    'These are suggestions; you decide what to order.':
        'Yeh sirf mashwaray hain; order aap tay karte hain.',
    'Treat it as a guess, not a promise.':
        'Isay andaza samjhein, pakki baat nahi.',
    'A product below cost loses money on every sale.':
        'Lagat se kam wali cheez har sale par nuqsan deti hai.',
    'Nothing is created until you approve the suggestion.':
        'Aap ki manzoori tak kuch nahi banta.',
    'Only the lines you tick change what customers owe.':
        'Sirf nishan wali lines gahakon ka udhaar badalti hain.',
    'The token is a secret key: paste it only here.':
        'Token khufiya chabi hai: sirf yahin paste karein.',
    'The customer receives it from your business number.':
        'Gahak ko yeh aap ke business number se milta hai.',
    'You can finish it later; selling works meanwhile.':
        'Baad mein bhi poora kar sakte hain; tab tak sale chalti hai.',
    'You can then choose it on a product.':
        'Phir isay cheez par chun sakte hain.',
    "The unpaid amount is added to that customer's balance.":
        'Bacha hua paisa us gahak ke udhaar mein jurta hai.',
    "Only a manager or an owner can type a discount; a customer's own discount applies by itself.":
        'Discount sirf manager ya malik likh sakta hai; gahak ka apna discount khud lagta hai.',
    'Their udhaar goes down, oldest bills first.':
        'Un ka udhaar kam hota hai, purane bill pehle.',
    'These are bills not yet fully paid.':
        'Yeh woh bill hain jin ke paise poore nahi mile.',
    'Printing again does not make a new sale.':
        'Dobara print karne se nayi sale nahi banti.',
    'Stock goes down and the money is added to your drawer.':
        'Stock kam hota hai aur paise galle mein jurte hain.',
    'It then appears on New sale.':
        'Phir yeh New sale par nazar aati hai.',
    'The new price is used from the next sale; old bills do not change.':
        'Nayi qeemat agli sale se lagti hai; purane bill nahi badalte.',
    'The reason is kept in the history.':
        'Wajah record mein rehti hai.',
    'Stock goes up and the cost price is updated by averaging.':
        'Stock barhta hai aur lagat ausat se nayi hoti hai.',
    'It is taken out of profit and, if paid in cash, out of the drawer.':
        'Yeh munafe se aur, naqad ho to, galle se ghatta hai.',
    'You need a customer to give udhaar.':
        'Udhaar dene ke liye gahak ka hona zaroori hai.',
    'You can then record purchases and what you owe them.':
        'Phir un se khareedari aur udhaar likh sakte hain.',
    'Profit is sales minus the cost of goods and expenses, plus other income.':
        'Munafa sale mein se maal ki lagat aur kharcha nikal kar, doosri aamdani jama kar ke banta hai.',
    'Your list appears in the menu under Your lists.':
        'Aap ki list menu mein Your lists ke neeche aati hai.',
    'This changes only how you hear and speak to it.':
        'Is se sirf sunne aur bolne ka tareeqa badalta hai.',
    'Only the Business Owner has this button. Write the code on paper; the old one stops working.':
        'Yeh button sirf Business Owner ke paas hai. Code kaghaz par likh lein; purana band ho jata hai.',
    'It applies on every new sale to that customer.':
        'Yeh us gahak ki har nayi sale par lagta hai.',
    'This is paid, sends only that picture, and every line still needs your check.':
        'Is ke paise lagte hain, sirf wohi tasveer jati hai, aur har line aap ne check karni hai.',
    'Rank by changes only the order of the list.':
        'Rank by sirf list ki tarteeb badalta hai.',
    'Take back damaged goods':
        'Kharab maal wapas lena',
    'Press Return items and type how many came back.':
        'Return items dabayein aur likhein kitne wapas aaye.',
    'Tick that the goods are damaged.':
        'Nishan lagayein ke maal kharab hai.',
    'Give a customer their own discount':
        'Gahak ko us ka apna discount dena',
    'Type Discount % on every sale.':
        'Discount % on every sale likhein.',
    'Make a new recovery code':
        'Naya recovery code banana',
    'Press New recovery code.':
        'New recovery code dabayein.',
    'Read a ledger photo with the online reader':
        'Register ki tasveer online reader se parhwana',
    'Press Check beside the page.':
        'Safhe ke saath Check dabayein.',
    'Press Read online, then Send and read.':
        'Read online dabayein, phir Send and read.',
    'Compare every line with the picture before importing.':
        'Import se pehle har line tasveer se milayein.',
    'See your best selling products':
        'Sab se zyada bikne wala maal dekhna',
    'Press Top products.':
        'Top products dabayein.',
    'Under Rank by choose revenue, quantity or profit.':
        'Rank by mein revenue, quantity ya profit chunein.',
    'cancel the whole sale; stock and money go back':
        'poori sale cancel; stock aur paise wapas',
    'cancelled; stock and money went back':
        'cancel; stock aur paise wapas gaye',
    'manager account':
        'manager ka account',
    'cashier account':
        'cashier ka account',
    "today's sales incl. tax, less returns":
        'aaj ki sale tax samet, wapsi nikaal kar',
    'sales since the 1st, less returns':
        'pehli tareekh se sale, wapsi nikaal kar',
    'sales − tax − cost of goods, 30 days':
        'sale − tax − maal ki lagat, 30 din',
    'gross profit + other income − expenses, 30 days':
        'kul munafa + doosri aamdani − kharchay, 30 din',
    'your own sales incl. tax':
        'aap ki apni sale tax samet',
    "today's net profit":
        'aaj ka saaf munafa',
    'what all open shifts should hold':
        'tamam khuli shifts mein itne paise hone chahiyein',
    'starting cash plus your cash movements':
        'shuru ke paise aur aap ke galle ka aana jana',
    'udhaar not yet paid':
        'udhaar jo abhi nahi mila',
    'unpaid purchases':
        'ada na ki hui khareedari',
    'Cancel sale (also called void) undoes a whole wrong sale. The goods go back into stock and the money is recorded as given back. Only a manager or an owner can do it, and it cannot be undone.':
        'Cancel sale (isay void bhi kehte hain) poori ghalat sale khatam karta hai. Maal stock mein wapas aata hai aur paisa wapas diya hua likha jata hai. Sirf manager ya owner kar sakta hai, aur yeh wapas nahi hota.',
    'Choose the dates above the report.':
        'Report ke upar tareekhein chunein.',
    'Choose who will use the phone.':
        'Chunein ke phone kaun istemal karega.',
    'Hold sale keeps a half done bill aside so you can serve the next person. Bring it back with the Held button.':
        'Hold sale adhoora bill ek taraf rakh deta hai taake aap agle gahak ko dekh saken. Held button se wapas layein.',
    "On the other shop's computer press Assistant, then Access, type the code, press Join business.":
        'Doosri dukan ke computer par Assistant, phir Access dabayein, code likhein aur Join business dabayein.',
    'Open the customer.':
        'Gahak ko kholein.',
    'Open the list under Lists.':
        'Lists mein woh list kholein.',
    'Press Add category.':
        'Add category dabayein.',
    'Press Add customer.':
        'Add customer dabayein.',
    'Press Add discount; for one product press its name in the cart.':
        'Add discount dabayein; ek cheez ke liye cart mein us ka naam dabayein.',
    'Press Add expense.':
        'Add expense dabayein.',
    'Press Add income.':
        'Add income dabayein.',
    'Press Add or take cash.':
        'Add or take cash dabayein.',
    'Press Add product.':
        'Add product dabayein.',
    'Press Add supplier.':
        'Add supplier dabayein.',
    'Press Add user.':
        'Add user dabayein.',
    'Press Adjust stock.':
        'Adjust stock dabayein.',
    'Press Back up now. Use More beside it to download a copy to keep elsewhere.':
        'Back up now dabayein. Doosri jagah copy rakhne ke liye saath wale More se download karein.',
    'Press Cancel order and confirm.':
        'Cancel order dabayein aur confirm karein.',
    'Press Cancel sale and confirm. Stock goes back.':
        'Cancel sale dabayein aur confirm karein. Stock wapas aa jata hai.',
    'Press Export to spreadsheet and choose the kind you want; the file is saved on this computer.':
        'Export to spreadsheet dabayein aur qisam chunein; file isi computer par save hoti hai.',
    'Press More beside the copy you want.':
        'Jo copy chahiye us ke saath More dabayein.',
    'Press More beside the entry.':
        'Entry ke saath More dabayein.',
    'Press More beside the order.':
        'Order ke saath More dabayein.',
    'Press My password.':
        'My password dabayein.',
    'Press New list.':
        'New list dabayein.',
    'Press Record purchase.':
        'Record purchase dabayein.',
    "Press Restore and confirm. Today's data is saved first. Then restart the app.":
        'Restore dabayein aur confirm karein. Pehle aaj ka data save hota hai. Phir app dobara chalayein.',
    'Press Reverse and confirm.':
        'Reverse dabayein aur confirm karein.',
    'Press Who owes you.':
        'Who owes you dabayein.',
    'Press the customer.':
        'Gahak ko dabayein.',
    'Press the person (suppliers are under Stock, Suppliers).':
        'Us shakhs ko dabayein (supplier Stock, Suppliers mein hain).',
    'Press the person.':
        'Us shakhs ko dabayein.',
    'Press the product.':
        'Product ko dabayein.',
    'Press the purchase.':
        'Purchase ko dabayein.',
    'Press the supplier.':
        'Supplier ko dabayein.',
    'Press your name at the top right.':
        'Upar daayein taraf apna naam dabayein.',
    'Shows why each count changed. Use Adjust stock when the shelf and the computer do not match, for example after counting, damage or loss.':
        'Yahan dikhta hai ke har ginti kyun badli. Jab shelf aur computer na milein, jaise ginti, kharabi ya nuqsan ke baad, to Adjust stock istemal karein.',
    'The people you buy from, those you owe first. Press one to see how much you owe and to record money you paid.':
        'Jin se aap maal khareedte hain, jin ka udhaar baqi hai woh pehle. Kisi ko dabayein: kitna dena hai dekhein aur diye hue paise likhein.',
    "The web dashboard gives you a private link that shows today's figures on your phone from anywhere, while the shop computer is on and online.":
        'Web dashboard aap ko ek niji link deta hai jis se aaj ke hisaab phone par kahin se bhi dikhte hain, jab tak dukan ka computer on aur online ho.',
    "The web dashboard shows your shop's figures on another phone or computer through a private link. Turn it on under Settings, Business. Anyone with the link can see them, so make a New link if it leaks.":
        'Web dashboard niji link se doosre phone ya computer par dukan ke hisaab dikhata hai. Settings, Business mein on karein. Link wala koi bhi dekh sakta hai, is liye link phail jaye to New link banayein.',
    'This is the first page. It shows today at a glance: how much you sold, the cash in the drawer, what needs your attention and, for the owner, money owed and profit for the last 30 days.':
        'Yeh pehla safha hai. Aaj ka haal ek nazar mein: kitni sale hui, galle mein kitna cash hai, kis cheez par tawajjo chahiye, aur owner ke liye udhaar aur pichhle 30 din ka munafa.',
    'To bring it back, press Held, then Resume.':
        'Wapas lane ke liye Held, phir Resume dabayein.',
    'Type the discount on the whole sale.':
        'Poori sale ka discount likhein.',
    'Use Archive beside a field, or Archive list at the bottom.':
        'Field ke saath Archive, ya neeche Archive list dabayein.',
    'What is on its way and what has arrived. Saving a purchase adds the goods to stock, and whatever you did not pay is written as money you owe the supplier.':
        'Kya maal aa raha hai aur kya aa chuka hai. Purchase save karne se maal stock mein judta hai, aur jo paisa nahi diya woh supplier ka udhaar likha jata hai.',
    'What you have asked a supplier to send, shown under Buying. Nothing is added to stock until you press Receive when the goods arrive.':
        'Jo maal aap ne supplier se mangwaya hai, Buying mein dikhta hai. Maal aane par Receive dabane tak stock mein kuch nahi judta.',
    'Your regular customers and their udhaar, those who owe first. Press one to see what they owe and to record money they pay.':
        'Aap ke pakke gahak aur un ka udhaar, jin par udhaar hai woh pehle. Kisi ko dabayein: kitna dena hai dekhein aur us ke diye paise likhein.',
    'bring in an old udhaar notebook':
        'purani udhaar ki copy andar layein',
    'expenses were more than sales profit and other income':
        'kharcha sale ke munafe aur doosri aamdani se zyada raha',
    'leave the app on this computer':
        'is computer par app se bahar niklein',
    'sales for each day':
        'har din ki sale',
    'sales for each month':
        'har mahine ki sale',
    'sales profit + other income − expenses, 30 days':
        'sale ka munafa + doosri aamdani − kharcha, 30 din',
    'show the boxes for cash in or out':
        'cash dalne ya nikalne ke khane dikhayein',
    'type a discount for the whole bill':
        'poore bill ka discount likhein',
    'open Staff':
        'Staff kholein',
    "copy a message template's words":
        'message ke namoonay ke alfaz copy karein',
    'show everything':
        'sab kuch dikhayein',
    'Press New order.':
        'New order dabayein.',
    'open the assistant from any screen':
        'kisi bhi screen se assistant kholein',
    'show older messages of your chat':
        'apni chat ke purane paigham dikhayein',
}
